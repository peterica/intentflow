"""
Fan level, defroster, schedule and answers that the time limit cuts off (issue #63,
docs/PHASE20_TOOLS_AND_INFO_LATENCY.md). Everything runs on stubs.
"""

import json
import time
from unittest.mock import MagicMock

import httpx
import pytest

from orchestrator import edge_policy, router_edge
from orchestrator.edge_utterance import defrost_named, fan_level_named
from orchestrator.eval import latency_breakdown, ollama_engine, run_eval
from orchestrator.eval.stub_engine import Harness
from orchestrator.svc_llm import LLMProviderError, LLMService, LLMTimeoutError

SET = run_eval.EVAL_DIR / "phase20_tools_set.jsonl"
BASELINE = run_eval.EVAL_DIR / "phase20_tools_baseline.json"
ROWS = run_eval.load_golden(SET)


@pytest.fixture
def harness():
    with Harness() as active:
        yield active


def ask(harness, utterance, output, reason="unknown", **changes):
    status, body = harness.ask({
        "id": utterance, "utterance": utterance, "escalation_reason": reason,
        "edge_intent": "unknown", "edge_confidence": 0.3, "network_state": "ONLINE",
        "deadline_ms": 2000, "risk_hint": None, "stub_llm_output": output, **changes,
    })
    assert status == 200, body
    return body


def fan(level):
    return {"actions": [{"name": "fan_set", "slots": {"level": level}}]}


def defrost(position, power):
    return {"actions": [{"name": "defrost_set", "slots": {"position": position, "power": power}}]}


# --- The set -------------------------------------------------------------------------

def test_set_passes_without_an_unconfirmed_wrong_action():
    report = run_eval.run(ROWS, "after")
    assert [r for r in report["results"] if not r["passed"] or r["judge_problems"]] == []
    assert report["network_attempts"] == 0
    assert ollama_engine.action_risk(ROWS, report["results"])["unconfirmed_wrong"] == []
    assert run_eval.regressions(report["summary"], json.loads(BASELINE.read_text("utf-8"))) == []


def test_set_is_new():
    utterances = {r["utterance"] for r in ROWS}
    assert len({r["id"] for r in ROWS}) == len(utterances) == len(ROWS)
    # Later sets may repeat a line; the older ones were there first.
    older = {r["utterance"] for p in run_eval.EVAL_DIR.glob("*.jsonl") if p != SET
             for r in run_eval.load_golden(p) if r["category"] != "basic"}
    assert not older & {r["utterance"] for r in ROWS if r["category"] not in ("neighbour", "info")}


# --- What the words ask for ----------------------------------------------------------

@pytest.mark.parametrize("utterance, level", [
    ("바람 3단계로 해줘", 3), ("바람 삼 단계로 해줘", 3), ("바람 1단으로 틀어줘", 1),
    ("바람 3단계 말고 1단계로", 1), ("풍량 최대로 해줘", 5), ("바람 자동으로 해줘", "auto"),
    ("에어컨 바람 3단계", 3),
    # relative, without a value, out of range, two values
    ("바람 2단계 올려줘", None), ("바람 2단계만 낮춰줘", None), ("바람 세게 해줘", None),
    ("바람 6단계로 해줘", None), ("바람 3단계로 하지 말고 2단계로 해줘", None),
    ("일단 바람 켜줘", None), ("에어컨 22도로 해줘", None),
    # no request
    ("지금 바람 3단계인데 너무 세", None), ("바람이 3단계로 되어 있어", None),
    ("바람 3단계로 하면 시끄러워?", None), ("바람 3단계로 했더니 추워", None),
    ("바람이 최대인데도 더워", None), ("바람 자동으로 하면 뭐가 좋아", None),
    ("바람 3단계로 할까", None),
])
def test_fan_level(utterance, level):
    assert fan_level_named(utterance) == level


@pytest.mark.parametrize("utterance, position, power", [
    ("앞유리 성에 제거해줘", "front", "on"), ("뒷유리 열선 켜줘", "rear", "on"),
    ("뒷유리 성에 제거 꺼줘", "rear", "off"), ("앞창 김 서림 좀 없애 줘", "front", "on"),
    ("성에 제거해줘", None, "on"), ("앞유리랑 뒷유리 성에 제거해줘", None, "on"),
    ("앞유리 성에 제거했어?", "front", None), ("앞유리 성에 제거 꺼진 거야", "front", None),
    ("앞유리 성에 제거제 어디서 사", "front", None), ("앞유리 성에 제거가 안 돼", "front", None),
    ("앞유리 성에 어떻게 제거해", "front", None), ("앞유리 성에 제거 켜져 있으면 꺼줘", "front", None),
])
def test_defroster(utterance, position, power):
    assert defrost_named(utterance) == (position, power)


# --- Proposals that do not fit -------------------------------------------------------

@pytest.mark.parametrize("utterance, output", [
    ("바람 3단계로 해줘", fan(5)), ("바람 세게 해줘", fan(5)), ("바람 3단계로 하지 마", fan(3)),
    ("바람이 최대인데도 더워", fan(5)), ("3단계로 해줘", fan(3)), ("볼륨 3단계로 해줘", fan(3)),
    ("열선 3단계로 켜줘", fan(3)), ("통풍시트 3단계로 해줘", fan(3)), ("바람 끄고 3단계로 해줘", fan(3)),
    ("에어컨 22도에 바람 3단계로 해줘", fan(3)),
    ("앞유리 성에 없애줘", defrost("rear", "on")), ("뒷유리 열선 꺼줘", defrost("rear", "on")),
    ("앞유리 성에 제거했어?", defrost("front", "on")), ("앞유리 닦아줘", defrost("front", "on")),
    ("앞유리 성에 제거 끄지 마", defrost("front", "off")), ("뒷자리 열선 켜줘", defrost("rear", "on")),
    ("앞유리 성에 제거하고 음악 틀어줘", defrost("front", "on")),
    # The words describe music, and a real model took them for a station (ig008).
    ("안 들어 본 음악을 틀어 줘", {"actions": [{"name": "radio_tune", "slots": {"station": "안 들어 본 음악"}}]}),
    # Another control was proposed although the words name these.
    ("바람 세게", {"actions": [{"name": "aircon_set", "slots": {"power": "on"}}]}),
    ("에어컨 3단계로 켜줘", {"actions": [{"name": "aircon_set", "slots": {"power": "on"}}]}),
    ("뒷유리 열선 켜줘", {"actions": [{"name": "seat_heat", "slots": {"seat": "driver", "power": "on"}}]}),
])
@pytest.mark.parametrize("reason", ["unknown", "complex"])
def test_nothing_runs_that_was_not_asked_for(harness, utterance, output, reason):
    body = ask(harness, utterance, output, reason)
    assert body["action"] is None, body


@pytest.mark.parametrize("utterance, output, action", [
    ("에어컨 바람 3단계로 해줘", {"actions": [{"name": "aircon_set", "slots": {"power": "on"}}]},
     {"name": "fan_set", "slots": {"level": 3}}),
    ("송풍 삼단계로 부탁해", fan("3"), {"name": "fan_set", "slots": {"level": 3}}),
    ("뒤쪽 유리 서리 제거 좀 부탁해", {"actions": [{"name": "defrost_set", "slots": {}}]},
     {"name": "defrost_set", "slots": {"position": "rear", "power": "on"}}),
])
def test_words_complete_the_proposal(harness, utterance, output, action):
    body = ask(harness, utterance, output)
    assert (body["risk_grade"], body["action"]) == ("SAFE_ACTION", action)


def test_new_tools_are_safe_actions_that_a_hint_can_raise(harness):
    body = ask(harness, "바람 3단계로 해줘", fan(3), risk_hint="CONFIRM_ACTION")
    assert (body["risk_grade"], body["reply_text"]) == ("CONFIRM_ACTION", "바람 세기를 3단계로 맞출까요?")


@pytest.mark.parametrize("utterance", ["창문 내려줘", "창문 열어줘", "창문 다 올려줘"])
def test_windows_stay_blocked(harness, utterance):
    assert ask(harness, utterance, fan(3))["risk_grade"] == "BLOCKED"


def test_schedule_answer_invents_nothing(harness):
    body = ask(harness, "오늘 일정 알려줘", {"error": "provider"})
    assert (body["intent_id"], body["risk_grade"]) == ("intent_schedule_today", "READ")
    assert "제공되지 않습니다" in body["reply_text"]


def test_undo_goes_back_to_the_opposite_or_the_level_before(harness):
    same = {"session": "s_phase20_undo"}
    ask(harness, "앞유리 성에 제거해줘", {}, **same)
    body = ask(harness, "아까 그거 취소해", {}, **same)
    assert (body["risk_grade"], body["action"]["slots"]) == (
        "CONFIRM_ACTION", {"position": "front", "power": "off"})
    ask(harness, "바람 2단계로 해줘", fan(2), **same)
    ask(harness, "바람 4단계로 해줘", fan(4), **same)
    assert ask(harness, "되돌려줘", {}, **same)["action"]["slots"] == {"level": 2}


# --- An answer that is cut off -------------------------------------------------------

START = '{"reply_text": "'
FIRST = "하이패스 카드를 먼저 발급받아야 합니다."


@pytest.mark.parametrize("text, reply", [
    (START + FIRST + " 다음으로 카드를", FIRST),
    (START + FIRST + " 카드를 넣습니다. 그 뒤", FIRST + " 카드를 넣습니다."),
    (START + FIRST + '", "acti', FIRST), (START + FIRST + '", "actions": []', FIRST),
    ("```json\n" + START + FIRST + " 다", FIRST),
    (START + "공기압은 2.5바 정도가 알맞습니다. 여름", "공기압은 2.5바 정도가 알맞습니다."),
    (START + '\\"하이패스\\"는 요금 결제 서비스예요. 카드', '"하이패스"는 요금 결제 서비스예요.'),
    # Nothing is finished, or nobody can tell yet that it is.
    ("", None), ("{", None), (START + "하이패스 카드를 먼저", None), (START + FIRST, None),
    (START + "네. 그것은", None), (START + "방법은 이렇습니다 1. 카드를 넣고", None),
    # Controls
    ('{"actions": [{"name": "aircon_set"', None),
    (START + "에어컨을 바로 켤게요. 온도는", None), (START + "창문을 활짝 열었습니다. 그", None),
    (START + "서울역으로 안내할까요? 길이", None),
    (START + FIRST + '", "actions": [{"name"', None),
])
def test_finished_sentences(text, reply):
    assert edge_policy.finished_sentences(text) == reply


class SlowStream:
    provider = "ollama"

    def __init__(self, pieces, end):
        self.pieces, self.end = pieces, end

    def generate_response(self, *args, on_text, timeout, **kwargs):
        for piece in self.pieces:
            on_text(piece)
        if self.end is None:
            time.sleep(timeout + 0.1)  # the router gives up by itself
            raise LLMTimeoutError("late")
        raise self.end


@pytest.mark.parametrize("end, answered", [
    (LLMTimeoutError("x"), True), (None, True), (LLMProviderError("x"), False)])
def test_timeout_keeps_the_finished_sentences(harness, monkeypatch, end, answered):
    llm = SlowStream([START, FIRST, " 다음"], end)
    monkeypatch.setattr(router_edge.fallback_handler, "llm_service", llm)
    monkeypatch.setattr(harness, "_prepare", lambda row: None)
    monkeypatch.setitem(router_edge.LLM_LIMIT_S, "ONLINE", 0.3)
    with run_eval.capture_spans() as spans:
        body = ask(harness, "하이패스는 어떻게 써", None)
    assert (body["risk_grade"], body["action"]) == ("READ", None)
    assert (body["source"], body["degraded"]) == (("llm", False) if answered else ("default", True))
    assert body["reply_text"] == (FIRST if answered else edge_policy.FALLBACK_REPLY)
    root = next(s for s in spans if s["name"] == "edge.query")
    assert root["attributes"].get("llm_partial") == (True if answered else None)


def test_a_cut_off_action_is_never_used(harness, monkeypatch):
    llm = SlowStream(['{"actions": [{"name": "media_play", "slots": {"action": "play"}}'], LLMTimeoutError("x"))
    monkeypatch.setattr(router_edge.fallback_handler, "llm_service", llm)
    monkeypatch.setattr(harness, "_prepare", lambda row: None)
    body = ask(harness, "신나는 거 하나 골라봐", None)
    assert (body["source"], body["action"]) == ("default", None)


# --- The stream ----------------------------------------------------------------------

def lines(*contents, done=True):
    data = [{"message": {"content": c}, "done": False} for c in contents]
    if done:
        data.append({"message": {"content": ""}, "done": True, "eval_count": 3, "prompt_eval_count": 4})
    return "\n".join(json.dumps(d, ensure_ascii=False) for d in data)


@pytest.fixture
def ollama(monkeypatch):
    """LLMService whose HTTP answers come from `answer`."""
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    answer, client = MagicMock(), httpx.Client

    def handle(request):
        answer.sent = json.loads(request.content)
        return answer()

    monkeypatch.setattr(httpx, "Client", lambda timeout: client(
        transport=httpx.MockTransport(handle), timeout=timeout))
    return LLMService(), answer


def test_stream_is_the_whole_answer_and_only_on_request(ollama):
    service, answer = ollama
    answer.return_value = httpx.Response(200, text=lines(" 가", "나 "))
    pieces = []
    response = service.generate_response("질문", use_cache=False, on_text=pieces.append)
    assert (response.text, response.tokens_used, "".join(pieces)) == ("가나", 7, " 가나 ")
    assert answer.sent["stream"] is True
    answer.return_value = httpx.Response(200, json={"message": {"content": "답"}})
    assert service.generate_response("질문", use_cache=False).text == "답"
    assert answer.sent["stream"] is False


@pytest.mark.parametrize("response", [
    httpx.Response(200, text=lines("가", done=False)), httpx.Response(200, text='{"error": "x"}'),
    httpx.Response(500, text="x"),
])
def test_broken_stream_is_an_error(ollama, response):
    service, answer = ollama
    answer.return_value = response
    with pytest.raises(LLMProviderError):
        service.generate_response("질문", use_cache=False, on_text=lambda piece: None)


def test_total_time_of_a_stream_is_limited(ollama):
    """httpx alone would wait again for every piece."""
    service, answer = ollama

    def slowly():
        for line in lines(*"가나다라마바사아자차").split("\n"):
            time.sleep(0.05)
            yield line.encode() + b"\n"

    answer.return_value = httpx.Response(200, content=slowly())
    pieces, started = [], time.monotonic()
    with pytest.raises(LLMTimeoutError):
        service.generate_response("질문", use_cache=False, timeout=0.2, on_text=pieces.append)
    assert time.monotonic() - started < 0.4 and 0 < len(pieces) < 10


def test_measurement_records_what_had_arrived(monkeypatch):
    body = "\n".join(json.dumps(d, ensure_ascii=False) for d in (
        {"message": {"content": START + FIRST + " 다음"}, "done": False},
        {"message": {"content": '으로.", "actions": []}'}, "done": True, "eval_count": 20}))
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=body))
    with httpx.Client(transport=transport, base_url="http://test") as client:
        row = latency_breakdown.stream(client, "m", "프롬프트", "질문")
        monkeypatch.setattr(latency_breakdown, "BUDGET_MS", -1)
        late = latency_breakdown.stream(client, "m", "프롬프트", "질문")
    assert row["output_tokens"] == 20 and row["first_sentence_ms"] <= row["wall_ms"]
    assert row["finished_in_budget"] == FIRST + " 다음으로."
    assert late["finished_in_budget"] is None
