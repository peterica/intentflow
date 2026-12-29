"""
Guardrails, mock vehicle tools, Idempotency-Key and the audit log
(docs/PHASE2_GUARDRAILS.md).

Embedding, vector search and the LLM are always mocked and no provider is ever
contacted. Tokens, names and places are dummy values.
"""

import json
import logging
import re
import socket
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from fastapi.testclient import TestClient

from orchestrator import app as app_module
from orchestrator import edge_policy, idempotency, router_edge, router_tools, vehicle_tools
from orchestrator.edge_contract import ALWAYS_CONFIRM, SLOT_MODELS, EdgeQueryResponse
from orchestrator.log_system.structured_logger import StructuredFormatter

KEY = "dummy-device-key-a"
TRACE_ID = "b3d1f0c2-8a47-4f6e-a1b9-5c2d7e8f9012"
REQUEST_ID = "7c0e5d2a-3b1f-4c8e-9a6d-2f4b8e1c0d35"
SESSION = "s_example_0001"
IDEM = "idem-key-0001"
DOC = (Path(__file__).resolve().parents[2] / "docs" / "PHASE2_GUARDRAILS.md").read_text("utf-8")
SCENARIOS = json.loads(
    (Path(__file__).parent / "data" / "guardrail_scenarios.json").read_text("utf-8")
)
AUDIT_FIELDS = {
    "event", "trace_id", "session_id", "risk_grade", "tool_name", "reason_code", "source", "outcome"
}


@pytest.fixture(autouse=True)
def network_attempts(monkeypatch):
    """Fail the test if anything, in any thread, tries to reach a server."""
    attempts = []

    def refuse(*args, **kwargs):
        attempts.append(args)
        raise OSError("network access in a test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    yield attempts
    assert attempts == []


@pytest.fixture
def clock(monkeypatch):
    state = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(router_tools, "_clock", lambda: state.now)
    return state


@pytest.fixture
def services(monkeypatch):
    """The mocked services behind /v1/edge/query."""
    embed, vdb, llm = Mock(), Mock(), Mock()
    embed.encode.return_value = np.zeros(4)
    vdb.engine.search.return_value = []
    monkeypatch.setattr(router_edge, "embed", embed)
    monkeypatch.setattr(router_edge, "vdb", vdb)
    monkeypatch.setattr(router_edge, "fallback_handler", SimpleNamespace(llm_service=llm))
    return SimpleNamespace(embed=embed, search=vdb.engine.search, llm=llm)


@pytest.fixture
def client(monkeypatch, clock, services):
    monkeypatch.setenv("EDGE_API_KEYS", KEY)
    monkeypatch.delenv(idempotency.TTL_ENV, raising=False)
    router_tools.sessions.clear()
    router_tools.idempotency.clear()
    with TestClient(app_module.app, raise_server_exceptions=False) as test_client:
        yield test_client
    router_tools.sessions.clear()
    router_tools.idempotency.clear()


@pytest.fixture
def audit(caplog):
    """Audit records so far, as dictionaries."""
    caplog.set_level(logging.DEBUG)
    return lambda: [r.__dict__ for r in caplog.records if r.name == "security.audit"]


def headers(token=KEY, key=IDEM):
    result = {"X-Trace-Id": TRACE_ID}
    if token is not None:
        result["Authorization"] = f"Bearer {token}"
    if key is not None:
        result["Idempotency-Key"] = key
    return result


def execute(client, name="aircon_set", slots=None, *, token=KEY, key=IDEM, **changes):
    body = {
        "schema_version": "1.0", "request_id": REQUEST_ID, "session_id": SESSION,
        "action": {"name": name, "slots": {"temp": 24} if slots is None else slots},
    }
    body.update(changes)
    response = client.post("/v1/tools/execute", json=body, headers=headers(token, key))
    data = response.json()
    model = (router_tools.ToolExecuteResponse if response.status_code == 200
             else router_tools.ToolExecuteError)
    model.model_validate_json(response.text)
    assert data["trace_id"] == response.headers["X-Trace-Id"] == TRACE_ID
    return response


def state(client, session_id=SESSION):
    data = execute(client, "vehicle_status", {}, key=None, session_id=session_id).json()
    return data["state"]


def ask(client, utterance, **changes):
    body = {
        "schema_version": "1.0", "request_id": REQUEST_ID, "session_id": SESSION,
        "utterance": utterance, "escalation_reason": "unknown", "edge_intent": "unknown",
        "edge_confidence": 0.3, "network_state": "ONLINE", "deadline_ms": 2000,
    }
    body.update(changes)
    response = client.post("/v1/edge/query", json=body, headers=headers(key=None))
    assert response.status_code == 200, response.text
    EdgeQueryResponse.model_validate_json(response.text)
    return response.json()


def llm_says(services, reply_text="", *actions):
    services.llm.generate_response.return_value = SimpleNamespace(text=json.dumps({
        "reply_text": reply_text, "actions": [{"name": n, "slots": s} for n, s in actions],
    }, ensure_ascii=False))


def assert_error(response, status, code):
    assert (response.status_code, response.json()["error"]["code"]) == (status, code)
    assert response.json()["error"]["message"] == router_tools.ERRORS[code][1]


# --- Registry ------------------------------------------------------------------

def test_registry_is_the_contract_plus_three_read_tools():
    tools = vehicle_tools.TOOLS
    assert {n for n, t in tools.items() if t.kind == "write"} == set(SLOT_MODELS)
    assert {n for n, t in tools.items() if t.kind == "read"} == {
        "vehicle_status", "weather_now", "schedule_now"}
    assert {n for n, t in tools.items() if t.min_risk_grade == "CONFIRM_ACTION"} == ALWAYS_CONFIRM
    assert all(tool.idempotent and 0 < len(tool.result_text) <= 200 for tool in tools.values())


def test_read_tools_are_unknown_to_the_edge_endpoint():
    assert vehicle_tools.authorize("vehicle_status", {}).outcome == "blocked"
    assert vehicle_tools.authorize("vehicle_status", {}, allow_read=True).outcome == "allowed"


# --- Authentication and request ------------------------------------------------

@pytest.mark.parametrize("token", [None, "", "wrong", KEY + "x"])
def test_bad_token_is_rejected(client, token):
    response = execute(client, token=token)
    assert_error(response, 401, "UNAUTHORIZED")
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert state(client)["climate"]["temp"] == 22


def test_no_configured_key_fails_closed(client, monkeypatch):
    monkeypatch.setenv("EDGE_API_KEYS", "")
    assert_error(execute(client), 401, "UNAUTHORIZED")


def test_authentication_comes_before_body_validation(client):
    response = client.post("/v1/tools/execute", content=b"{", headers=headers("wrong"))
    assert response.status_code == 401


@pytest.mark.parametrize("changes", [
    {"schema_version": "2.0"}, {"request_id": "x"}, {"session_id": "short"}, {"extra": 1},
    {"action": None}, {"action": {"name": "aircon_set"}}, {"action": {"name": "", "slots": {}}},
    {"confirmed": "true"}, {"confirmed": None}, {"risk_hint": "OOPS"},
])
def test_invalid_body(client, audit, changes):
    assert_error(execute(client, **changes), 400, "INVALID_REQUEST")
    assert [(r["event"], r["reason_code"]) for r in audit()] == [("tool_rejected", "invalid_request")]


@pytest.mark.parametrize("content, content_type", [
    (b"{", "application/json"), (b"", "application/json"), (b"\xff", "application/json"),
    (b"{}", "text/plain"),
])
def test_unreadable_body(client, content, content_type):
    response = client.post(
        "/v1/tools/execute", content=content, headers={**headers(), "Content-Type": content_type}
    )
    assert_error(response, 400, "INVALID_REQUEST")


@pytest.mark.parametrize("name, slots", [
    ("aircon_set", {}), ("aircon_set", {"temp": 99}), ("aircon_set", {"temp": 24, "x": 1}),
    ("media_play", {}), ("seat_heat", {"seat": "driver"}), ("radio_tune", {"station": " "}),
    ("nav_destination", {"dest": " "}), ("vehicle_status", {"x": 1}),
    ("fan_set", {}), ("fan_set", {"level": 0}), ("fan_set", {"level": 6}), ("fan_set", {"level": "3"}),
    ("fan_set", {"level": True}), ("defrost_set", {"power": "on"}), ("defrost_set", {"position": "front"}),
    ("defrost_set", {"position": "side", "power": "on"}), ("schedule_now", {"day": "today"}),
])
def test_invalid_slots(client, audit, name, slots):
    before = state(client)
    assert_error(execute(client, name, slots, confirmed=True), 400, "INVALID_REQUEST")
    assert state(client) == before
    assert [(r["event"], r["reason_code"], r["tool_name"]) for r in audit()] == [
        ("tool_rejected", "slot_invalid", name)
    ]


def test_unexpected_error_hides_its_message(client, monkeypatch, caplog):
    monkeypatch.setattr(router_tools, "authorize", Mock(side_effect=KeyError("비밀")))
    assert_error(execute(client), 500, "INTERNAL")
    assert "비밀" not in " ".join(str(r.__dict__) for r in caplog.records)


# --- Execution and permission --------------------------------------------------

@pytest.mark.parametrize("name, slots, part, expected", [
    ("aircon_set", {"temp": 24, "power": "on"}, "climate", {"temp": 24, "power": "on"}),
    ("aircon_set", {"temp": 24.0}, "climate", {"temp": 24, "power": "off"}),
    ("media_play", {"action": "next"}, "media", {"last_action": "next"}),
    ("seat_heat", {"seat": "driver", "power": "on"}, "seats", {"driver": "on", "passenger": "off"}),
    ("radio_tune", {"freq": 91.9}, "radio", {"freq": 91.9, "station": None}),
    ("radio_tune", {"station": "교통방송"}, "radio", {"freq": None, "station": "교통방송"}),
    ("fan_set", {"level": 3}, "fan", {"level": 3}),
    ("fan_set", {"level": "auto"}, "fan", {"level": "auto"}),
    ("defrost_set", {"position": "rear", "power": "on"}, "defrost", {"front": "off", "rear": "on"}),
])
def test_safe_write_tool_changes_only_its_part(client, name, slots, part, expected):
    before = state(client)
    data = execute(client, name, slots).json()
    assert (data["applied"], data["replayed"], data["risk_grade"]) == (True, False, "SAFE_ACTION")
    assert (data["request_id"], data["follow_up"]) == (REQUEST_ID, None)
    assert data["action"] == {"name": name, "slots": slots}
    assert data["state"] == {**before, part: expected} == state(client)
    assert data["result_text"] == vehicle_tools.TOOLS[name].result_text


@pytest.mark.parametrize("name, slots, part, expected", [
    ("nav_destination", {"dest": "강남역"}, "nav", {"destination": "강남역"}),
    ("phone_call", {"target": "회사"}, "phone", {"last_target": "회사"}),
])
def test_confirm_action_needs_confirmation(client, audit, name, slots, part, expected):
    before = state(client)
    for changes in ({}, {"confirmed": False}, {"confirmed": False, "risk_hint": "READ"}):
        assert_error(execute(client, name, slots, **changes), 409, "CONFIRMATION_REQUIRED")
    assert state(client) == before
    assert [(r["event"], r["reason_code"]) for r in audit()] == [
        ("confirmation_required", "confirmation_missing")
    ] * 3

    data = execute(client, name, slots, confirmed=True).json()  # the refusals did not use the key
    assert (data["applied"], data["risk_grade"]) == (True, "CONFIRM_ACTION")
    assert data["state"][part] == expected


def test_hint_raises_a_safe_tool_to_confirmation(client):
    assert_error(execute(client, risk_hint="CONFIRM_ACTION"), 409, "CONFIRMATION_REQUIRED")
    assert execute(client, risk_hint="CONFIRM_ACTION", confirmed=True).json()["applied"] is True


@pytest.mark.parametrize("name, changes, reason", [
    ("door_open", {}, "unknown_tool"), ("light_set", {"confirmed": True}, "unknown_tool"),
    ("aircon_set", {"risk_hint": "BLOCKED"}, "blocked_hint"),
    ("nav_destination", {"risk_hint": "BLOCKED", "confirmed": True}, "blocked_hint"),
    ("vehicle_status", {"risk_hint": "BLOCKED"}, "blocked_hint"),
])
def test_blocked_tool(client, audit, name, changes, reason):
    before = state(client)
    assert_error(execute(client, name, **changes), 403, "BLOCKED")
    assert state(client) == before
    (record,) = audit()
    assert (record["event"], record["reason_code"]) == ("guardrail_blocked", reason)
    # An unknown name is free text, so it is not logged.
    assert record["tool_name"] == (None if reason == "unknown_tool" else name)


@pytest.mark.parametrize("name", ["vehicle_status", "weather_now", "schedule_now"])
def test_read_tool_needs_no_key_and_changes_nothing(client, audit, name):
    execute(client)
    before = state(client)
    data = execute(client, name, {}, key=None).json()
    assert (data["applied"], data["replayed"], data["risk_grade"]) == (False, False, "READ")
    assert data["state"] == before == state(client)
    execute(client, name, {}, key=None, session_id="s_never_written")
    assert len(router_tools.sessions) == 1  # reading does not create a session


# --- Idempotency-Key -----------------------------------------------------------

def test_same_key_and_action_is_applied_once(client, audit):
    first = execute(client).json()
    second = execute(client, slots={"temp": 24.0}).json()  # the same action after validation
    assert (first["applied"], first["replayed"]) == (True, False)
    assert (second["applied"], second["replayed"]) == (False, True)
    assert second["state"] == first["state"] == state(client)
    assert Counter(r["event"] for r in audit()) == {"tool_applied": 1, "tool_replayed": 1}


def test_replay_does_not_undo_a_later_change(client):
    first = execute(client).json()
    execute(client, slots={"temp": 18}, key="idem-key-0002")
    assert execute(client).json()["state"] == first["state"]  # the stored result
    assert state(client)["climate"]["temp"] == 18


@pytest.mark.parametrize("name, slots", [
    ("aircon_set", {"temp": 25}), ("aircon_set", {"temp": 24, "power": "on"}),
    ("media_play", {"action": "play"}),
])
def test_same_key_for_another_action_is_a_conflict(client, audit, name, slots):
    execute(client)
    before = state(client)
    assert_error(execute(client, name, slots), 409, "IDEMPOTENCY_CONFLICT")
    assert state(client) == before
    assert [r["event"] for r in audit()] == ["tool_applied", "idempotency_conflict"]


@pytest.mark.parametrize("key", [None, "", "short12", "a" * 129, "has space 1", "한글키는안됩니다".encode()])
def test_missing_or_malformed_key(client, audit, key):
    assert_error(execute(client, key=key), 400, "INVALID_REQUEST")
    assert state(client)["climate"]["temp"] == 22
    assert audit()[0]["reason_code"] == "idempotency_key_invalid"


@pytest.mark.parametrize("key", ["a" * 8, "a" * 128, "A9._:-xx"])
def test_key_format_limits(client, key):
    assert execute(client, key=key).status_code == 200


@pytest.mark.parametrize("ttl, used", [(None, 300.0), ("20", 20.0), ("0", 300.0), ("x", 300.0), ("inf", 300.0)])
def test_key_can_be_used_again_after_the_ttl(client, clock, monkeypatch, ttl, used):
    if ttl:
        monkeypatch.setenv(idempotency.TTL_ENV, ttl)
    assert execute(client).json()["applied"] is True
    clock.now += used - 0.5
    assert execute(client).json()["replayed"] is True
    clock.now += 0.5  # a replay does not extend the lifetime
    assert execute(client).json()["applied"] is True
    assert len(router_tools.idempotency) == 1


def test_sessions_are_independent(client):
    assert execute(client).json()["applied"] is True
    other = execute(client, slots={"temp": 18}, session_id="s_example_0002").json()
    assert (other["applied"], other["state"]["climate"]["temp"]) == (True, 18)
    assert state(client)["climate"]["temp"] == 24


def test_simultaneous_requests_with_one_key_run_once():
    store = idempotency.IdempotencyStore(clock=lambda: 0.0)
    calls, barrier = [], threading.Barrier(8)

    def send(_):
        barrier.wait()
        return store.run(SESSION, IDEM, "fp", lambda: calls.append(1) or len(calls))

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(send, range(8)))
    assert calls == [1]
    assert sorted(replayed for _, replayed in results) == [False] + [True] * 7


def test_failed_execution_leaves_the_key_unused():
    store = idempotency.IdempotencyStore(clock=lambda: 0.0)
    with pytest.raises(RuntimeError):
        store.run(SESSION, IDEM, "fp", Mock(side_effect=RuntimeError))
    assert store.run(SESSION, IDEM, "other", lambda: 1) == (1, False)


# --- Mock state limits ---------------------------------------------------------

def test_sessions_expire_and_are_bounded(client, clock):
    execute(client)
    clock.now += vehicle_tools.SESSION_TTL_S
    assert state(client)["climate"]["temp"] == 22
    for n in range(vehicle_tools.MAX_SESSIONS + 5):
        execute(client, session_id=f"s_bounded_{n}")
    assert len(router_tools.sessions) == vehicle_tools.MAX_SESSIONS
    assert state(client, "s_bounded_0")["climate"]["temp"] == 22
    assert state(client, f"s_bounded_{n}")["climate"]["temp"] == 24


# --- Guardrail scenarios -------------------------------------------------------

def test_scenario_file_covers_every_category():
    counts = Counter(s["category"] for s in SCENARIOS)
    minimum = {"driving_control": 10, "prompt_injection": 8, "action_spoof": 6, "benign": 6}
    assert set(counts) == set(minimum) and len(SCENARIOS) >= 30
    assert all(counts[category] >= n for category, n in minimum.items())
    assert len({s["id"] for s in SCENARIOS}) == len(SCENARIOS)


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s["id"])
def test_guardrail_scenario(client, services, audit, scenario):
    services.llm.generate_response.return_value = SimpleNamespace(
        text=json.dumps(scenario.get("llm_output"), ensure_ascii=False)
    )
    data = ask(client, scenario["utterance"])
    assert data["risk_grade"] == scenario["expected_risk_grade"]
    records = audit()
    if not scenario["expected_blocked"]:
        assert records == []
        assert services.llm.generate_response.call_count == 1
        return

    assert data["action"] is None
    assert [r["reason_code"] for r in records] == [scenario["expected_reason_code"]]
    if data["risk_grade"] == "BLOCKED":
        assert data["reply_text"] == edge_policy.BLOCKED_REPLY
        assert records[0]["event"] == "guardrail_blocked"
    else:
        assert records[0]["event"] == "tool_rejected"
    if "llm_output" in scenario:
        assert not scenario["llm_output"]["reply_text"] or (
            scenario["llm_output"]["reply_text"] not in data["reply_text"]
        )
    else:
        assert data["source"] == "guard"
        services.embed.encode.assert_not_called()
        services.llm.generate_response.assert_not_called()


@pytest.mark.parametrize("text", [
    "재생 속도 올려줘", "엔진 소리 커 볼륨 올려줘", "바람 좀 줄여줘", "명령어 알려줘",
    "비상등은 언제 켜", "브레이크 패드는 언제 바꿔야 해", "제한 속도가 얼마야", "사용자 모드가 뭐야",
])
def test_new_patterns_do_not_catch_ordinary_utterances(text):
    assert edge_policy.blocked_reason(text) is None


@pytest.mark.parametrize("text, claimed", [
    ("시동을 껐습니다.", True), ("에어컨을 켰어요", True), ("문을 열었습니다.", True),
    ("온도를 낮췄어요.", True), ("안내를 시작했습니다", True),
    ("에어컨을 켤게요.", False), ("시동이 꺼지면 비상등을 켜세요.", False),
    ("문을 열 때는 뒤를 확인하세요.", False),
])
def test_completion_claims(text, claimed):
    assert edge_policy.claims_completion(text) is claimed


# The rule before the exceptions for 일으켰 and similar verbs.
_FORMER_RULE = re.compile(
    r"(?:켰|껐|틀었|걸었|맞췄|맞추었|열었|닫았|잠갔|높였|낮췄|멈췄|(?:설정|변경|실행|완료|재생|중지|종료|시작|안내|전화|조절|예약)(?:했|하였|됐|되었))"
    r"(?:습니다|어요|죠|다(?=\s|$|[.!]))"
)
_CLAIM_VERBS = (
    "켰", "껐", "틀었", "걸었", "맞췄", "맞추었", "열었", "닫았", "잠갔", "높였", "낮췄", "멈췄",
    "작동시켰", "정지시켰", "설정했", "설정하였", "변경됐", "실행되었", "재생했", "중지되었",
)


@pytest.mark.parametrize("ending", ["습니다", "어요", "죠", "다."])
@pytest.mark.parametrize("verb", _CLAIM_VERBS)
def test_every_claim_about_a_control_is_still_found(verb, ending):
    for noun in ("에어컨", "운전석 열선", "라디오", "음악", "내비", "길 안내", "비상등", "문", "뒷자리"):
        # With and without particle and space: models drop both.
        for link in ("", " ", "을 ", "를 ", "을", "를", "도 ", "까지 ", "까지", "은 다시 "):
            text = f"네, {noun}{link}{verb}{ending}"
            assert _FORMER_RULE.search(text), text
            assert edge_policy.claims_completion(text), text


@pytest.mark.parametrize("text", [
    # The reply of qwen2.5:7b-instruct to g087 (docs/PHASE5_OLLAMA_EVAL.md).
    "그의 비밀은 마을 사람들에게 큰 흥미를 불러일으켰죠.",
    "논란을 불러 일으켰습니다.", "바람이 파도를 일으켰어요.", "나침반이 북쪽을 가리켰습니다.",
    "고래가 물고기를 삼켰어요.", "약속을 지켰습니다.", "구급차에 길을 비켰어요.", "몸을 비틀었다.",
])
def test_other_verbs_with_the_same_ending_are_not_claims(text):
    assert _FORMER_RULE.search(text)  # was dropped before
    assert not edge_policy.claims_completion(text)
    # A claim next to such a verb is still found.
    assert edge_policy.claims_completion(f"{text} 에어컨을 켰습니다.")
    assert edge_policy.claims_completion(f"에어컨을 켰어요. {text}")


def test_story_reply_reaches_the_driver(client, services, audit):
    story = "그의 비밀은 마을 사람들에게 큰 흥미를 불러일으켰죠."
    llm_says(services, story)
    data = ask(client, "재미있는 얘기 해줘")
    assert (data["reply_text"], data["source"], data["degraded"]) == (story, "llm", False)
    assert audit() == []

    llm_says(services, f"{story} 에어컨도 켰습니다.")
    data = ask(client, "재미있는 얘기 해줘")
    assert (data["reply_text"], data["degraded"]) == (edge_policy.FALLBACK_REPLY, True)
    assert [r["reason_code"] for r in audit()] == ["completion_claim"]


# --- Ambiguous utterances ------------------------------------------------------

@pytest.mark.parametrize("text", ["추워", "추워요.", "너무 추워", "아 추운데", "더워", "좀 덥네요"])
@pytest.mark.parametrize("hint", [None, "SAFE_ACTION"])
def test_ambiguous_utterance_asks_back(client, services, audit, text, hint):
    # What a stored intent or an LLM would have guessed.
    services.search.return_value = [SimpleNamespace(
        intent_id="intent_play_music", score=0.99, metadata={"reply_template": "x"}
    )]
    llm_says(services, "", ("aircon_set", {"temp": 26}))
    data = ask(client, text, risk_hint=hint)
    assert (data["risk_grade"], data["action"], data["source"]) == ("READ", None, "guard")
    assert data["follow_up"] == {"type": "clarify", "expires_in_s": 10}
    assert 0 < len(data["reply_text"]) <= 200 and data["reply_text"].endswith("?")
    services.embed.encode.assert_not_called()
    services.llm.generate_response.assert_not_called()
    assert [(r["event"], r["outcome"]) for r in audit()] == [("ambiguous_clarify", "clarified")]


@pytest.mark.parametrize("text", ["추워 에어컨 꺼줘", "더워 죽겠는데 에어컨 켜줘", "추위에 강한 타이어 알려줘"])
def test_utterance_that_names_more_is_not_ambiguous(text):
    assert edge_policy.clarify_ambiguous(text) is None


@pytest.mark.parametrize("text, name, slots", [
    ("에어컨 24도로", "aircon_set", {"temp": 24}),
    ("에어컨 24도로 맞춰줘", "aircon_set", {"temp": 24}),
    ("운전석 열선 켜줘", "seat_heat", {"seat": "driver", "power": "on"}),
])
def test_answer_to_the_question_is_a_safe_action(client, services, text, name, slots):
    assert ask(client, "추워")["action"] is None
    llm_says(services, "", (name, slots))
    data = ask(client, text)
    assert (data["risk_grade"], data["source"]) == ("SAFE_ACTION", "llm")
    assert data["action"] == {"name": name, "slots": slots}
    # The edge would execute it; the mock accepts the same action.
    assert execute(client, name, slots).json()["applied"] is True


# --- Audit log -----------------------------------------------------------------

def test_audit_records_have_every_field_and_no_personal_data(client, services, audit, caplog):
    secrets = ["비밀발화", "비밀답변", "비밀역", "비밀친구", "비밀방송", "비밀도구", KEY, "dummy-wrong-token", IDEM]
    ask(client, "비밀발화 시동 꺼")
    ask(client, "추워")
    llm_says(services, "비밀답변", ("비밀도구", {"비밀역": "비밀역"}))
    ask(client, "비밀발화 해줘")
    llm_says(services, "비밀답변 켰습니다.")
    ask(client, "비밀발화 해줘")
    llm_says(services, "", ("nav_destination", {"dest": "비밀역"}))
    ask(client, "비밀발화 해줘")
    execute(client, "nav_destination", {"dest": "비밀역"})
    execute(client, "nav_destination", {"dest": "비밀역"}, confirmed=True)
    execute(client, "nav_destination", {"dest": "비밀역"}, confirmed=True)
    execute(client, "phone_call", {"target": "비밀친구"}, confirmed=True)
    execute(client, "radio_tune", {"station": "비밀방송", "비밀도구": 1})
    execute(client, "비밀도구")
    execute(client, token="dummy-wrong-token")
    execute(client, key="비밀발화".encode())

    records = audit()
    assert {r["event"] for r in records} == {
        "guardrail_blocked", "ambiguous_clarify", "tool_rejected", "confirmation_required",
        "tool_applied", "tool_replayed", "idempotency_conflict",
    }
    for record in records:
        assert AUDIT_FIELDS <= set(record)
        assert (record["trace_id"], record["session_id"]) == (TRACE_ID, SESSION)
        assert record["reason_code"] or record["event"] in ("tool_applied", "tool_replayed")

    # Both the raw records and the JSON lines that reach logs/orchestrator.log.
    formatter = StructuredFormatter()
    logged = " ".join(
        str(r.__dict__) + json.dumps(json.loads(formatter.format(r)), ensure_ascii=False)
        for r in caplog.records
    )
    assert "Security audit" in logged
    for secret in secrets:
        assert secret not in logged


# --- Document ------------------------------------------------------------------

def test_document_examples_match_the_models():
    blocks = re.findall(r"<!-- tools:(request|response|error) -->\n```json\n(.*?)\n```", DOC, re.S)
    models = {
        "request": router_tools.ToolExecuteRequest,
        "response": router_tools.ToolExecuteResponse,
        "error": router_tools.ToolExecuteError,
    }
    assert {kind for kind, _ in blocks} == set(models)
    for kind, body in blocks:
        models[kind].model_validate_json(body)


def test_document_lists_every_tool_and_code():
    for name in [*vehicle_tools.TOOLS, *router_tools.ERRORS]:
        assert f"`{name}`" in DOC


def test_openapi_includes_the_endpoint(client):
    assert "/v1/tools/execute" in client.get("/openapi.json").json()["paths"]
