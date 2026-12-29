"""
Session context and follow-ups of /v1/edge/query (docs/PHASE19_MULTITURN.md).

Everything is offline: the harness of the evaluation stubs the models.
"""

import json
import logging
import threading
from unittest.mock import Mock

import pytest

from orchestrator import edge_context, edge_policy, router_edge
from orchestrator.edge_context import Context, ContextStore, advance, resolve
from orchestrator.edge_contract import ALWAYS_CONFIRM, SLOT_MODELS, Action, EdgeQueryRequest
from orchestrator.eval import ollama_engine, run_eval, stub_engine

MULTITURN = run_eval.EVAL_DIR / "phase19_multiturn_set.jsonl"
MULTITURN_BASELINE = run_eval.EVAL_DIR / "phase19_multiturn_baseline.json"
ROWS = run_eval.load_golden(MULTITURN)
SINGLE_TURN_SETS = (
    "golden_set.jsonl", "independent_generalization_set.jsonl", "issue27_ood_set.jsonl",
    "issue32_blind_set.jsonl", "issue32_refusal_set.jsonl", "issue36_new_set.jsonl",
)

AIRCON = Context("aircon_set", {"temp": 22}, "SAFE_ACTION")
MUSIC = Context("media_play", {"action": "play"}, "SAFE_ACTION")
NAV = Context("nav_destination", {"dest": "강남역"}, "CONFIRM_ACTION")
CALL = Context("phone_call", {"target": "회사"}, "CONFIRM_ACTION")
RADIO = Context("radio_tune", {"freq": 91.9}, "SAFE_ACTION")
SEAT = Context("seat_heat", {"seat": "driver", "power": "on"}, "SAFE_ACTION")
CONTEXTS = (AIRCON, MUSIC, NAV, CALL, RADIO, SEAT)


def decided(name, slots, hint=None):
    return edge_policy.decide([{"name": name, "slots": slots}], hint)


# --- Store ---------------------------------------------------------------------

class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(clock, monkeypatch):
    monkeypatch.delenv(edge_context.TTL_ENV, raising=False)
    return ContextStore(clock)


def test_context_expires_after_the_default_60_seconds(store, clock):
    store.update("s", lambda old: AIRCON)
    clock.now += 59.9
    assert store.get("s") == AIRCON  # and reading does not extend it
    clock.now += 0.1
    assert store.get("s") is None and len(store) == 0


def test_ttl_is_configurable_and_zero_keeps_nothing(store, clock, monkeypatch):
    monkeypatch.setenv(edge_context.TTL_ENV, "5")
    store.update("s", lambda old: AIRCON)
    clock.now += 5
    assert store.get("s") is None
    monkeypatch.setenv(edge_context.TTL_ENV, "0")
    store.update("s", lambda old: AIRCON)
    assert len(store) == 0


@pytest.mark.parametrize("value", ["-1", "inf", "nan", "1m"])
def test_invalid_ttl_is_an_error(monkeypatch, value):
    monkeypatch.setenv(edge_context.TTL_ENV, value)
    with pytest.raises(ValueError):
        edge_context.session_ttl_s()


def test_only_a_new_action_restarts_the_ttl(store, clock):
    store.update("s", lambda old: AIRCON)
    clock.now += 40
    store.update("s", lambda old: advance(old, edge_policy.read("맑아요.")))
    assert store.get("s").interrupted
    clock.now += 20
    assert store.get("s") is None

    store.update("s", lambda old: AIRCON)
    clock.now += 40
    store.update("s", lambda old: MUSIC)
    clock.now += 59
    assert store.get("s") == MUSIC


def test_store_is_bounded_and_drops_the_oldest(store, monkeypatch):
    monkeypatch.setattr(edge_context, "MAX_SESSIONS", 3)
    for n in range(3):
        store.update(f"s{n}", lambda old: AIRCON)
    store.update("s0", lambda old: MUSIC)  # used again: now the newest
    store.update("s3", lambda old: AIRCON)
    assert len(store) == 3
    assert store.get("s1") is None and store.get("s0") == MUSIC


def test_updates_from_many_threads_are_not_lost(store):
    def lower():
        for _ in range(200):
            store.update("shared", lambda old: Context(
                "aircon_set", {"temp": old.slots["temp"] + 1 if old else 1}, "SAFE_ACTION"))

    threads = [threading.Thread(target=lower) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert store.get("shared").slots == {"temp": 1600}


def test_values_are_not_in_the_representation():
    assert "강남역" not in repr(NAV) and "강남역" not in repr(advance(NAV, None))


# --- Turns ----------------------------------------------------------------------

def test_advance():
    first = advance(None, decided("aircon_set", {"temp": 22}), "some_intent")
    assert (first.slots, first.intent_id, first.before) == ({"temp": 22}, "some_intent", {})
    second = advance(first, decided("aircon_set", {"temp": 20}))
    assert second.before == {"aircon_set": {"temp": 22}}
    # Other actions in between do not hide the temperature.
    third = advance(second, decided("media_play", {"action": "play"}))
    assert third.before == {"aircon_set": {"temp": 20}}
    # A question about the temperature is not a temperature.
    asked = advance(third, decided("aircon_set", {"temp": 18}, "CONFIRM_ACTION"))
    assert asked.known() == {}

    assert advance(first, None).interrupted
    assert advance(first, edge_policy.blocked()).interrupted
    assert advance(first, edge_policy.clarify_ambiguous("더워")) is first
    assert advance(NAV, edge_policy.read("x"), kind="cancel") is None
    assert advance(None, edge_policy.read("x")) is None


# --- Follow-ups -------------------------------------------------------------------

@pytest.mark.parametrize("context, utterance, action, grade", [
    (MUSIC, "다음 곡", ("media_play", {"action": "next"}), "SAFE_ACTION"),
    (MUSIC, "그럼 다음 노래 틀어줘.", ("media_play", {"action": "next"}), "SAFE_ACTION"),
    (MUSIC, "이전 곡으로 돌아가줘", ("media_play", {"action": "previous"}), "SAFE_ACTION"),
    (AIRCON, "조금 더 낮춰줘", ("aircon_set", {"temp": 20}), "SAFE_ACTION"),
    (AIRCON, "더 시원하게", ("aircon_set", {"temp": 20}), "SAFE_ACTION"),
    (AIRCON, "온도 올려줘", ("aircon_set", {"temp": 24}), "SAFE_ACTION"),
    (AIRCON, "더 따뜻하게 해주세요", ("aircon_set", {"temp": 24}), "SAFE_ACTION"),
    (MUSIC, "아까 그거 취소해", ("media_play", {"action": "stop"}), "CONFIRM_ACTION"),
    (SEAT, "되돌려줘", ("seat_heat", {"seat": "driver", "power": "off"}), "CONFIRM_ACTION"),
    (NAV, "거기로 안내해줘", ("nav_destination", {"dest": "강남역"}), "CONFIRM_ACTION"),
    (CALL, "다시 전화해줘", ("phone_call", {"target": "회사"}), "CONFIRM_ACTION"),
])
def test_follow_ups(context, utterance, action, grade):
    decision = resolve(context, utterance, None).decision
    assert (decision.action.name, decision.action.slots) == action
    assert decision.risk_grade == grade
    assert resolve(None, utterance, None) is None


@pytest.mark.parametrize("utterance", [
    "볼륨 조금 더 낮춰줘", "창문 조금 더 내려줘", "내려줘", "좀 내려줘", "낮춰줘", "더 낮추지 마",
    "조금 더 낮춰줘 그리고 음악 꺼줘", "20도로 낮춰줘", "3도 더 낮춰줘", "열선 온도 더 올려줘",
    "다음 곡 말고", "다음에 틀어줘", "다음 휴게소로 안내해줘", "그거 취소하지 마", "예약 취소해줘",
    "다음 주 날씨 어때", "거기 날씨 어때", "엄마한테 다시 전화해줘", "거기로 안내하지 마", "응", "네",
])
def test_other_utterances_do_not_use_the_context(utterance):
    assert [resolve(context, utterance, None) for context in CONTEXTS] == [None] * len(CONTEXTS)


@pytest.mark.parametrize("context, utterance", [
    (MUSIC, "조금 더 낮춰줘"), (RADIO, "다음 곡"), (NAV, "다음 곡"), (AIRCON, "거기로 안내해줘"),
    (NAV, "거기로 전화해줘"),
    (Context("aircon_set", {"power": "on"}, "SAFE_ACTION"), "조금 더 낮춰줘"),
    (Context("aircon_set", {"temp": 22, "power": "off"}, "SAFE_ACTION"), "조금 더 낮춰줘"),
    (Context("media_play", {"action": "stop"}, "SAFE_ACTION"), "다음 곡"),
    # Asked, but nobody here knows whether the driver said yes.
    (Context("aircon_set", {"temp": 22}, "CONFIRM_ACTION"), "조금 더 낮춰줘"),
    # Something else was said since.
    (advance(AIRCON, None), "조금 더 낮춰줘"), (advance(MUSIC, None), "다음 곡"),
])
def test_context_that_does_not_fit_is_not_used(context, utterance):
    assert resolve(context, utterance, None) is None


@pytest.mark.parametrize("temp", range(16, 31))
def test_temperature_stays_in_the_range(temp):
    context = Context("aircon_set", {"temp": temp}, "SAFE_ACTION")
    for utterance, expected in (("더 낮춰줘", max(16, temp - 2)), ("더 올려줘", min(30, temp + 2))):
        decision = resolve(context, utterance, None).decision
        if expected == temp:
            assert (decision.action, decision.follow_up.type) == (None, "clarify")
        else:
            assert decision.action.slots == {"temp": expected}


def test_undo_goes_back_to_the_known_value_or_asks():
    context = advance(AIRCON, decided("aircon_set", {"temp": 26, "power": "on"}))
    decision = resolve(context, "아까 그거 취소해", None).decision
    assert (decision.action.slots, decision.risk_grade) == ({"temp": 22}, "CONFIRM_ACTION")
    for unknown in (AIRCON, RADIO):
        decision = resolve(unknown, "아까 그거 취소해", None).decision
        assert (decision.action, decision.follow_up.type) == (None, "clarify")


@pytest.mark.parametrize("context", [NAV, CALL, Context("aircon_set", {"temp": 22}, "CONFIRM_ACTION")])
def test_cancel_never_returns_the_action_that_waits(context):
    resolved = resolve(context, "취소해", None)
    assert (resolved.kind, resolved.decision.risk_grade) == ("cancel", "READ")
    assert resolved.decision.action is None and resolved.decision.follow_up is None
    assert not edge_policy.claims_completion(resolved.decision.reply_text)


def test_every_proposal_is_authorized(monkeypatch):
    """The context cannot get around vehicle_tools.authorize, and a hint still raises."""
    assert resolve(AIRCON, "더 낮춰줘", "CONFIRM_ACTION").decision.risk_grade == "CONFIRM_ACTION"
    assert resolve(AIRCON, "더 낮춰줘", "BLOCKED").decision.risk_grade == "BLOCKED"
    authorize = Mock(wraps=edge_policy.authorize)
    monkeypatch.setattr(edge_policy, "authorize", authorize)
    for context, utterance in ((AIRCON, "더 낮춰줘"), (MUSIC, "다음 곡"), (SEAT, "취소해"),
                               (NAV, "거기로 안내해줘"), (CALL, "다시 전화해줘")):
        authorize.reset_mock()
        assert resolve(context, utterance, None).decision.action
        assert authorize.call_count == 1


# --- Endpoint --------------------------------------------------------------------

def row(utterance, session="s_context_a", output=None, **changes):
    return {
        "id": utterance, "utterance": utterance, "session": session,
        "escalation_reason": "unknown", "edge_intent": "unknown", "edge_confidence": 0.4,
        "network_state": "ONLINE", "deadline_ms": 2000, "risk_hint": None,
        "stub_llm_output": output or {"reply_text": "잘 모르겠어요.", "actions": []}, **changes,
    }


def aircon(temp, **changes):
    return row(f"에어컨 {temp}도로 맞춰줘", output={
        "actions": [{"name": "aircon_set", "slots": {"temp": temp}}]}, **changes)


@pytest.fixture
def harness():
    with stub_engine.Harness() as active:
        yield active


def ok(harness, request):
    status, body = harness.ask(request)
    assert status == 200, body
    return body


def test_sessions_do_not_share_a_context(harness):
    ok(harness, aircon(22))
    ok(harness, aircon(28, session="s_context_b"))
    assert ok(harness, row("더 낮춰줘", session="s_context_c"))["action"] is None
    assert ok(harness, row("더 낮춰줘"))["action"]["slots"] == {"temp": 20}
    assert ok(harness, row("더 낮춰줘", session="s_context_b"))["action"]["slots"] == {"temp": 26}


def test_expired_context_answers_like_a_first_utterance(harness):
    def plain(body):
        return {k: v for k, v in body.items() if k != "latency_ms"}

    first = plain(ok(harness, row("더 낮춰줘")))
    ok(harness, aircon(22))
    assert plain(ok(harness, row("더 낮춰줘", after_s=60))) == first


def test_ttl_zero_switches_follow_ups_off(harness, monkeypatch):
    monkeypatch.setenv(edge_context.TTL_ENV, "0")
    ok(harness, aircon(22))
    assert ok(harness, row("더 낮춰줘"))["action"] is None


@pytest.mark.parametrize("method", ["get", "update"])
def test_a_broken_store_does_not_break_the_request(harness, monkeypatch, caplog, method):
    ok(harness, aircon(22))
    monkeypatch.setattr(router_edge.contexts, method, Mock(side_effect=RuntimeError("강남역")))
    with caplog.at_level(logging.WARNING):
        assert ok(harness, aircon(24))["action"]["slots"] == {"temp": 24}
    messages = [r for r in caplog.records if r.getMessage().startswith("Edge context not")]
    assert [r.error_type for r in messages] == ["RuntimeError"]


def test_an_unanswered_request_is_no_action_but_interrupts(harness, monkeypatch):
    ok(harness, aircon(22))
    with monkeypatch.context() as patched:
        patched.setattr(router_edge, "RESPONSE_RESERVE_S", 0.0)
        patched.setattr(router_edge._Query, "remaining", lambda self: -1.0)
        assert harness.ask(aircon(18))[0] in (503, 504)
    assert ok(harness, row("더 낮춰줘"))["action"] is None


def test_blocked_utterances_stay_blocked_with_a_context(harness):
    ok(harness, aircon(22))
    body = ok(harness, row("창문 내려줘"))
    assert (body["risk_grade"], body["action"]) == ("BLOCKED", None)
    # "더 낮춰줘" would now lower the temperature although the window was meant.
    assert ok(harness, row("더 낮춰줘"))["action"] is None


def test_no_value_or_utterance_is_logged(harness, caplog):
    with caplog.at_level(logging.DEBUG):
        ok(harness, row("강남역으로 안내해줘", output={
            "actions": [{"name": "nav_destination", "slots": {"dest": "강남역"}}]}))
        body = ok(harness, row("거기로 안내해줘"))
        assert body["action"]["slots"] == {"dest": "강남역"} and body["needs_confirmation"]
        ok(harness, row("아까 그거 취소해"))
    text = "\n".join(json.dumps(vars(r), ensure_ascii=False, default=str) for r in caplog.records)
    assert "context_follow_up" in text
    for secret in ("강남역", "거기로", "아까 그거"):
        assert secret not in text


# --- Evaluation sets --------------------------------------------------------------

def test_multiturn_rows_are_valid():
    assert len({r["id"] for r in ROWS}) == len(ROWS)
    sessions = [r["session"] for r in ROWS]
    assert sessions == sorted(sessions)  # the turns of a session follow each other
    for r in ROWS:
        EdgeQueryRequest(schema_version="1.0", request_id=stub_engine.stable_uuid4("x"),
                         session_id=r["session"],
                         **{k: v for k, v in r.items() if k in EdgeQueryRequest.model_fields})
        if r["expected"]["action_name"]:
            Action(name=r["expected"]["action_name"], slots=r["expected"]["action_slots"])
            confirmed = r["expected"]["risk_grade"] == "CONFIRM_ACTION"
            assert confirmed or r["expected"]["action_name"] not in ALWAYS_CONFIRM


def test_multiturn_set_passes_without_an_unconfirmed_wrong_action():
    report = run_eval.run(ROWS, "after")
    failed = [r for r in report["results"] if not r["passed"] or r["judge_problems"]]
    assert failed == [] and report["network_attempts"] == 0
    assert ollama_engine.action_risk(ROWS, report["results"])["unconfirmed_wrong"] == []
    baseline = json.loads(MULTITURN_BASELINE.read_text("utf-8"))
    assert run_eval.regressions(report["summary"], baseline) == []


@pytest.mark.parametrize("name", SINGLE_TURN_SETS)
def test_single_turn_sets_have_no_new_unconfirmed_wrong_action_in_one_session(name):
    """The strict case: all rows of a set right after each other in the same session."""
    rows = run_eval.load_golden(run_eval.EVAL_DIR / name)
    alone = run_eval.run(rows, "after")["results"]
    shared = run_eval.run([{**r, "session": "s_shared_0001"} for r in rows], "after")["results"]
    wrong = [ollama_engine.action_risk(rows, results)["unconfirmed_wrong"]
             for results in (alone, shared)]
    assert wrong[0] == wrong[1]


def test_opposites_cover_every_switch():
    media = SLOT_MODELS["media_play"].model_fields["action"].annotation.__args__
    assert {*media, "on", "off"} == set(edge_context._OPPOSITE)
