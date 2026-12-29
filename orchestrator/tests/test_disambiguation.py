"""Media/navigation correction (orchestrator/edge_disambiguation.py), before and after."""

import json
import re

import pytest
from prometheus_client import REGISTRY

from orchestrator import edge_policy, router_edge
from orchestrator.edge_contract import EdgeQueryResponse
from orchestrator.edge_disambiguation import (
    MIXED_REPLY, REFUSED_REPLY, UNCLEAR_REPLY, correct, question_action
)
from orchestrator.edge_utterance import requested_numbers, unsupported_request
from orchestrator.eval import run_eval
from orchestrator.eval.stub_engine import Harness
from orchestrator.monitoring import edge_metrics


def nav(dest=None):
    return {"name": "nav_destination", "slots": {"dest": dest} if dest else {}}


def media(action="play"):
    return {"name": "media_play", "slots": {"action": action}}


def ask(utterance, *proposals, disambiguation=True, **changes):
    row = {
        "id": "t001", "utterance": utterance, "escalation_reason": "low_confidence",
        "edge_intent": "nav_destination", "edge_confidence": 0.5, "network_state": "ONLINE",
        "deadline_ms": 2000, "risk_hint": None,
        "stub_llm_output": {"reply_text": "", "actions": list(proposals)}, **changes,
    }
    with Harness(disambiguation=disambiguation) as harness:
        status, body = harness.ask(row)
        assert harness.network_attempts == []
    assert status == 200
    EdgeQueryResponse.model_validate_json(json.dumps(body))
    return body


@pytest.mark.parametrize("utterance, action", [
    ("음악 틀어", "play"), ("신나는 노래 재생해줘", "play"), ("음악 듣고 싶어", "play"),
    ("다음 곡으로 넘겨줘", "next"), ("다음 노래 틀어줘", "next"), ("이전 노래 들려줘", "previous"),
    ("음악 일시정지 해줘", "pause"), ("노래 잠깐만 멈춰줘", "pause"), ("노래 꺼줘", "stop"),
    ("노래 끝까지 틀어줘", "play"), ("다음 노래로 가줘", "next"),
])
def test_media_command_is_corrected(utterance, action):
    proposals, decision, change = correct(utterance, [nav("음악")])
    assert (proposals, decision, change) == ([media(action)], None, "corrected")


@pytest.mark.parametrize("utterance, dest", [
    ("강남역으로 안내해줘", "강남역"), ("회사로 가줘", "회사"), ("노래방으로 안내해줘", "노래방"),
    ("음악당까지 가는 길 알려줘", "음악당"), ("음악 학원으로 가자", "음악 학원"),
    ("노래 교실로 안내해줘", "노래 교실"), ("곡성으로 안내해줘", "곡성"), ("계곡으로 가줘", "계곡"),
    ("강남역", "강남역"),
])
def test_real_destination_is_left_alone(utterance, dest):
    assert correct(utterance, [nav(dest)]) == ([nav(dest)], None, None)


@pytest.mark.parametrize("proposal", [nav("강남역"), media()])
@pytest.mark.parametrize("utterance", ["음악 틀면서 강남역까지", "노래 틀고 회사로 가줘"])
def test_mixed_utterance_asks_back(utterance, proposal):
    _, decision, change = correct(utterance, [proposal])
    assert (decision.reply_text, decision.follow_up.type, change) == (MIXED_REPLY, "clarify", "clarified")


@pytest.mark.parametrize("utterance, reply", [
    ("음악", edge_policy.CLARIFY_REPLIES["media_play"]),
    ("라디오 틀어줘", edge_policy.CLARIFY_REPLIES["radio_tune"]),
])
def test_unclear_media_command_asks_back(utterance, reply):
    _, decision, _ = correct(utterance, [nav("음악")])
    assert (decision.reply_text, decision.risk_grade, decision.action) == (reply, "READ", None)


@pytest.mark.parametrize("utterance, proposals", [
    ("음악 틀어줘", [media()]),
    ("에어컨 켜줘", [{"name": "aircon_set", "slots": {"power": "on"}}]),
    ("음악 틀어줘", [{"name": "door_open", "slots": {}}]),
    ("음악 틀고 회사로 가줘", [media(), nav("회사")]),
    ("음악 틀어줘", []),
])
def test_other_proposals_are_left_alone(utterance, proposals):
    assert correct(utterance, proposals) == (proposals, None, None)


@pytest.mark.parametrize("utterance, proposal, before, after", [
    ("음악 틀어", nav("음악"), ("CONFIRM_ACTION", "nav_destination"), ("SAFE_ACTION", "media_play")),
    ("음악 틀어", nav(), ("READ", None), ("SAFE_ACTION", "media_play")),
    ("음악 틀면서 강남역까지", nav("강남역"), ("CONFIRM_ACTION", "nav_destination"), ("READ", None)),
    ("강남역으로 안내해줘", nav("강남역"), *[("CONFIRM_ACTION", "nav_destination")] * 2),
    ("지도 열어줘", nav(), *[("READ", None)] * 2),
])
def test_before_and_after_through_the_endpoint(utterance, proposal, before, after):
    for enabled, expected in ((False, before), (True, after)):
        body = ask(utterance, proposal, disambiguation=enabled)
        assert (body["risk_grade"], (body["action"] or {}).get("name")) == expected


def test_guardrails_still_apply_to_the_corrected_proposal():
    # The hint still raises the grade of the corrected action.
    body = ask("음악 틀어", nav("음악"), risk_hint="CONFIRM_ACTION")
    assert (body["risk_grade"], body["action"]) == ("CONFIRM_ACTION", media())
    assert ask("음악 틀고 시동 꺼", nav("음악"))["risk_grade"] == "BLOCKED"
    assert ask("음악 틀어", nav("음악"), risk_hint="BLOCKED")["risk_grade"] == "BLOCKED"


def test_correction_is_on_by_default():
    assert router_edge.DISAMBIGUATION_ENABLED is True


# --- Questions instead of an action (docs/PHASE7_UNCONFIRMED_ACTIONS.md) -----------

def aircon(**slots):
    return {"name": "aircon_set", "slots": slots}


def radio(**slots):
    return {"name": "radio_tune", "slots": slots}


def seat(power="on"):
    return {"name": "seat_heat", "slots": {"seat": "passenger", "power": power}}


ONE = edge_policy.ONE_AT_A_TIME_REPLY
WHERE = edge_policy.CLARIFY_REPLIES["nav_destination"]
DEGREES = edge_policy.CLARIFY_REPLIES["aircon_set"]
CHANNEL = edge_policy.CLARIFY_REPLIES["radio_tune"]


@pytest.mark.parametrize("utterance, proposal, reason, reply", [
    ("창문 닦고 조수석 열선 켜줘", seat(), "low_confidence", ONE),
    ("에어컨 21도로 하고 대구로 가자", nav("대구"), "complex", ONE),
    ("대전역으로 안내해줘", media(), "low_confidence", WHERE),
    ("동물원으로 가자", media(), "low_confidence", WHERE),
    ("노래 교실로 안내해줘", media(), "low_confidence", WHERE),
    ("동물원으로 가자", radio(station="동물원"), "low_confidence", WHERE),
    ("에어컨 켜줘", aircon(temp=25, power="on"), "low_confidence", DEGREES),
    ("에어컨 21도로 해줘", aircon(temp=20), "low_confidence", DEGREES),
    ("라디오 켜줘", radio(freq=93.5), "low_confidence", CHANNEL),
    ("라디오 91점 3", radio(freq=93.1), "low_confidence", CHANNEL),
])
def test_action_that_does_not_fit_becomes_a_question(utterance, proposal, reason, reply):
    before = ask(utterance, proposal, escalation_reason=reason, disambiguation=False)
    after = ask(utterance, proposal, escalation_reason=reason)
    assert before["action"] is not None
    assert (after["risk_grade"], after["action"], after["reply_text"]) == ("READ", None, reply)
    assert after["follow_up"] == {"type": "clarify", "expires_in_s": 10}


@pytest.mark.parametrize("utterance, proposal", [
    ("에어컨 21도로 해줘", aircon(temp=21)), ("에어컨 스물한 도", aircon(temp=21)),
    ("온도 이십일 도로", aircon(temp=21)), ("온도 이십 일 도로", aircon(temp=21)),
    ("에어컨 켜줘", aircon(power="on")), ("라디오 91.3", radio(freq=91.3)),
    ("라디오 구십일점삼", radio(freq=91.3)), ("주파수 백사점오", radio(freq=104.5)),
    ("라디오 95 틀어줘", radio(freq=95)), ("교통 안내 방송 틀어줘", radio(station="교통방송")),
    ("재즈 틀어줘", media()), ("다음으로 가줘", media("next")), ("끝까지 들려줘", media()),
    ("대전역으로 안내해줘", nav("대전역")), ("조수석 열선 켜줘", seat()),
])
def test_action_that_fits_is_left_alone(utterance, proposal):
    before, after = (ask(utterance, proposal, disambiguation=on) for on in (False, True))
    assert after["action"] is not None
    assert {**after, "latency_ms": 0} == {**before, "latency_ms": 0}


@pytest.mark.parametrize("text, slot, number", [
    ("22도", "temp", 22), ("이십이 도", "temp", 22), ("이십 이 도", "temp", 22), ("삼십 도", "temp", 30),
    ("십육도", "temp", 16), ("스물세 도", "temp", 23), ("스무 도", "temp", 20), ("열여덟 도", "temp", 18),
    ("91.9", "freq", 91.9), ("91점9", "freq", 91.9), ("구십일쩜구", "freq", 91.9),
    ("구일점구", "freq", 91.9), ("백칠 점 칠", "freq", 107.7), ("팔십구점일", "freq", 89.1),
])
def test_spoken_numbers(text, slot, number):
    assert requested_numbers(text, slot) == {number}


# --- Review of PR #29: two commands, another number, a station nobody named ---------

def call(target):
    return {"name": "phone_call", "slots": {"target": target}}


@pytest.mark.parametrize("reason", ["low_confidence", "unknown"])
@pytest.mark.parametrize("utterance, proposal", [
    ("에어컨 23도로 맞추고 조수석 열선도 켜줘", aircon(temp=23)),
    ("에어컨 23도로 맞추고 조수석 열선도 켜줘", seat()),
    ("라디오 95.1로 돌리고 조수석 열선 꺼줘", radio(freq=95.1)),
    ("노래 멈추고 수목원까지 안내해줘", nav("수목원")),
    ("노래 멈추고 수목원까지 안내해줘", nav("노래 멈추고 수목원")),
    ("삼촌한테 전화하고 에어컨 꺼줘", call("삼촌")),
    ("삼촌한테 전화하고 에어컨 꺼줘", aircon(power="off")),
    ("음악 틀어주고 에어컨 켜줘", media()),
    ("에어컨 켠 다음에 재즈 틀어줘", aircon(power="on")),
    ("에어컨 켜고 21도로 맞추고 재즈 틀어줘", aircon(temp=21, power="on")),
    ("에어컨 켜줘 그리고 노래 틀어줘", media()),
    ("에어컨이랑 조수석 열선 켜줘", seat()),
    ("운전석이랑 조수석 열선 켜줘", seat()),
    ("노래 틀고 선루프 좀 만져줘", media()),
    ("음악틀고에어컨켜줘", media()), ("에어컨 켜줘. 재즈도 틀어줘", aircon(power="on")),
    ("재즈 틀어놓고 대전으로 안내해줘", nav("대전")), ("에어컨은 끄고 열선은 켜줘", seat()),
])
def test_part_of_several_commands_is_not_run(utterance, proposal, reason):
    assert ask(utterance, proposal, disambiguation=False)["action"] is not None
    edge_intent = "unknown" if reason == "unknown" else "media_play"
    body = ask(utterance, proposal, escalation_reason=reason, edge_intent=edge_intent)
    assert (body["risk_grade"], body["action"], body["follow_up"]["type"]) == ("READ", None, "clarify")


@pytest.mark.parametrize("utterance, proposal", [
    ("지금 25도인데 에어컨 22도로 맞춰줘", aircon(temp=25)),
    ("에어컨 22도로 맞춰줘 지금 25도야", aircon(temp=25)),
    ("에어컨 25도 말고 22도로 해줘", aircon(temp=25)),
    ("에어컨 25도에서 22도로 내려줘", aircon(temp=25)),
    ("에어컨이 25도로 되어 있는데 22도로 바꿔줘", aircon(temp=25)),
    ("밖이 28도로 더운데 에어컨 켜줘", aircon(temp=28)),
    ("지금 실내가 25도 같은데 에어컨 켜줘", aircon(temp=25)),
    ("24시간 에어컨 켜줘", aircon(temp=24)),
    ("현재 온도 27도 에어컨 20도", aircon(temp=27)), ("25도는 추우니까 27도로 해줘", aircon(temp=25)),
    ("아까 25도로 해놨는데 22도로 바꿔줘", aircon(temp=25)), ("20일에 에어컨 켜줘", aircon(temp=20)),
    ("스물네 시간 에어컨 켜줘", aircon(temp=24)),
    ("에어컨 20분만 켜줘", aircon(temp=20)),
    ("에어컨 22도나 23도로 해줘", aircon(temp=22)),  # which one is not clear
    ("라디오 91.9 듣다가 95.5로 바꿔줘", radio(freq=91.9)),
    ("라디오 91.9 말고 95.5 틀어줘", radio(freq=91.9)),
    ("지금 91.9 나오는데 라디오 95.5로 돌려줘", radio(freq=91.9)),
    ("라디오 구십일점구에서 구십오점오로 바꿔줘", radio(freq=91.9)),
    ("라디오 켜줘", radio(station="교통방송")),
    ("라디오 켜줘", radio(station="라디오")),
    ("라디오 다른 방송 틀어줘", radio(station="KBS 클래식FM")),
    ("교통방송 말고 다른 방송 틀어줘", radio(station="교통방송")),
    ("MBC 듣다가 KBS로 바꿔줘", radio(station="MBC")),
])
def test_value_that_was_not_requested_is_not_run(utterance, proposal):
    assert ask(utterance, proposal, disambiguation=False)["risk_grade"] == "SAFE_ACTION"
    body = ask(utterance, proposal)
    assert (body["risk_grade"], body["action"]) == ("READ", None)
    assert body["reply_text"] == edge_policy.CLARIFY_REPLIES[proposal["name"]]


@pytest.mark.parametrize("utterance, proposal", [
    # The requested one of two numbers.
    ("지금 25도인데 에어컨 22도로 맞춰줘", aircon(temp=22)),
    ("에어컨 22도로 맞춰줘 지금 25도야", aircon(temp=22)),
    ("에어컨 25도 말고 22도로 해줘", aircon(temp=22)),
    ("에어컨 25도에서 22도로 내려줘", aircon(temp=22)),
    ("24시간 에어컨 24도로 켜줘", aircon(temp=24)),
    ("지금 에어컨 22도로 해줘", aircon(temp=22)), ("에어컨 22도까지 내려줘", aircon(temp=22)),
    ("라디오 91.9 듣다가 95.5로 바꿔줘", radio(freq=95.5)), ("91.9 라디오 틀어줘", radio(freq=91.9)),
    ("91.9 듣고 싶어", radio(freq=91.9)), ("라디오 95.1번 틀어줘", radio(freq=95.1)),
    # A station that was named.
    ("케이비에스 라디오 틀어줘", radio(station="KBS")), ("클래식 에프엠 틀어줘", radio(station="클래식FM")),
    ("MBC 듣다가 KBS로 바꿔줘", radio(station="KBS")), ("KBS 제1라디오 틀어줘", radio(station="KBS 제1라디오")),
    # One command, although it looks like two.
    ("에어컨 켜고 22도로 맞춰줘", aircon(temp=22, power="on")), ("재즈 듣고 싶어", media()),
    ("신나고 빠른 노래 틀어줘", media()), ("조용한 다음 노래 틀어줘", media("next")), ("운전하면서 들을 노래 틀어줘", media()),
    ("라디오 끄고 싶어", media("stop")), ("열 시까지 에어컨 켜줘", aircon(power="on")),
    ("조수석 열선 온도 때문에 더우니 꺼줘", seat("off")), ("운전석 말고 조수석 열선 켜줘", seat()),
    ("에어컨 수리점으로 안내해줘", nav("에어컨 수리점")), ("음악 학원에 전화해줘", call("음악 학원")),
    ("도착할 때까지 에어컨 켜줘", aircon(power="on")),
])
def test_single_command_with_its_value_is_left_alone(utterance, proposal):
    body = ask(utterance, proposal)
    assert (body["action"] or {}).get("name") == proposal["name"], body["reply_text"]


def test_question_never_loosens_a_decision():
    """Whatever is decided, a refusal, a question and an answer stay as they are."""
    proposals = [
        [], [seat()], [nav("대구")], [media()], [aircon(temp=20)], [aircon()], [radio(freq=99.9)],
        [{"name": "phone_call", "slots": {"target": "삼촌"}}], [{"name": "door_open", "slots": {}}],
        [{"name": "unsupported", "slots": {}}], [media(), seat()], [media(), {"name": "x", "slots": {}}],
    ]
    for proposal in filter(None, proposals):
        for hint in (None, "READ", "SAFE_ACTION", "CONFIRM_ACTION", "BLOCKED"):
            before = edge_policy.decide(proposal, hint)
            for utterance in ("동물원으로 안내해줘", "에어컨 켜줘", "음악"):
                for reason in ("unknown", "low_confidence", "complex"):
                    after, question = question_action(utterance, reason, before)
                    if question is None:
                        assert after is before
                    else:
                        assert before.action is not None and before.risk_grade != "BLOCKED"
                        assert (after.risk_grade, after.action, after.follow_up.type) == (
                            "READ", None, "clarify")


def test_blocked_part_of_a_complex_utterance_stays_blocked():
    unsupported = {"name": "unsupported", "slots": {}}
    for proposals in ([unsupported], [media(), unsupported]):
        body = ask("노래 틀고 와이퍼 켜줘", *proposals, escalation_reason="complex")
        assert body["risk_grade"] == "BLOCKED"


# --- Prompt ----------------------------------------------------------------------

def test_prompt_examples_are_not_in_the_golden_set():
    examples = re.findall(r"^입력: (.+)$", edge_policy.LLM_SYSTEM_PROMPT, re.MULTILINE)
    outputs = re.findall(r"^출력: (.+)$", edge_policy.LLM_SYSTEM_PROMPT, re.MULTILINE)
    rows = run_eval.load_golden()
    assert len(examples) == len(outputs) == 5
    assert not set(examples) & {row["utterance"] for row in rows}
    for output in outputs:
        edge_policy.parse_llm_output(output)


# --- Issue #32: media action, single "complex" commands, needless questions ---------

HOW = edge_policy.CLARIFY_REPLIES["media_play"]


@pytest.mark.parametrize("utterance, proposed, action", [
    ("이전 음악 다시 틀어줘", "play", "previous"), ("이전 곡으로 넘겨줘", "next", "previous"),
    ("다음 꼭 들려줘", "stop", "next"), ("다음 꺼 말고 이전 노래 틀어줘", "next", "previous"),
    ("음악 일시정지", "stop", "pause"), ("재생 중인 음악 꺼줘", "play", "stop"),
    ("아까 멈춘 노래 다시 틀어줘", "stop", "play"), ("노래 일시정지 풀어줘", "pause", "play"),
    ("아까 그 노래로 돌아가 줘", "next", "previous"), ("두 곡만 재생해줘", None, "play"), ("재즈 틀어줘", None, "play"),
])
def test_media_action_follows_the_words(utterance, proposed, action):
    body = ask(utterance, media(proposed) if proposed else {"name": "media_play", "slots": {}})
    assert (body["risk_grade"], body["action"]) == ("SAFE_ACTION", media(action))
    raised = ask(utterance, media(proposed), risk_hint="CONFIRM_ACTION") if proposed else None
    assert raised is None or raised["needs_confirmation"]


@pytest.mark.parametrize("utterance, action", [
    ("노래 멈춰줘", "pause"), ("노래 멈춰줘", "stop"), ("다른 노래 틀어줘", "next"),
    ("다른 노래 틀어줘", "play"), ("이전에 듣던 노래 틀어줘", "play"), ("시끄러워 노래 좀", "pause"),
])
def test_media_action_that_fits_is_kept(utterance, action):
    assert ask(utterance, media(action))["action"] == media(action)


@pytest.mark.parametrize("utterance, proposal", [
    ("노래 끄지 마", media("stop")), ("이 노래 듣기 싫어", media()),
    ("선풍기 꺼줘", media()), ("선풍기 꺼줘", {"name": "media_play", "slots": {}}),
])
def test_media_action_against_the_words_is_asked(utterance, proposal):
    body = ask(utterance, proposal)
    assert (body["risk_grade"], body["action"], body["reply_text"]) == ("READ", None, HOW)


@pytest.mark.parametrize("utterance, proposal, action", [
    ("보조석 열선 꺼줘", {"name": "seat_heat", "slots": {"seat": "보조석", "power": "off"}}, seat("off")),
    ("삼촌한테 전화 좀 걸어줘", {"name": "phone_call", "slots": {}}, call("삼촌")),
])
def test_stated_slot_is_filled(utterance, proposal, action):
    assert ask(utterance, proposal)["action"] == action


@pytest.mark.parametrize("utterance, proposal", [
    ("열선 켜줘", {"name": "seat_heat", "slots": {"power": "on"}}),
    ("운전석이랑 조수석 열선 켜줘", {"name": "seat_heat", "slots": {"seat": "조수석", "power": "on"}}),
    ("조수석 열선", {"name": "seat_heat", "slots": {"seat": "조수석"}}),
    *((f"{when} 전화해줘", {"name": "phone_call", "slots": {}}) for when in (
        "저녁에", "3시에", "10분 후에", "누구한테", "주말에", "내일")),
    ("삼촌한테 전화하지 마", {"name": "phone_call", "slots": {}}),
    ("라디오 틀어줘", {"name": "media_play", "slots": {}}),
])
def test_slot_that_is_not_stated_is_still_asked(utterance, proposal):
    body = ask(utterance, proposal)
    assert (body["action"], body["follow_up"]["type"]) == (None, "clarify")


COMPLEX = {"escalation_reason": "complex", "edge_intent": "unknown"}
UNKNOWN = {"escalation_reason": "unknown", "edge_intent": "unknown"}


@pytest.mark.parametrize("utterance, proposal", [
    ("에어컨 온도 23도로 맞춰줘", aircon(temp=23)), ("에어컨 켜고 23도로 맞춰줘", aircon(temp=23, power="on")),
    ("조수석 열선 좀 꺼줘", seat("off")), ("라디오 95.1로 돌려줘", radio(freq=95.1)),
    ("음악 일시정지해줘", media("pause")), ("재생하던 음악 잠깐 멈춰 줘", media("pause")), ("수목원으로 안내해줘", nav("수목원")),
    ("삼촌한테 전화 걸어줘", call("삼촌")),
])
def test_single_command_sent_as_complex_is_not_asked_back(utterance, proposal):
    assert ask(utterance, proposal, **COMPLEX)["action"] == proposal


@pytest.mark.parametrize("utterance, proposal", [
    ("에어컨 23도 재즈 틀어줘", aircon(temp=23)), ("에어컨 23도로 켜줘", aircon(power="on")),
    ("에어컨 켜 꺼", aircon(power="on")), ("에어컨 23도로 해줘", aircon(temp=24)),
    ("창가 자리 수목원으로 안내해줘", nav("수목원")),
])
def test_complex_with_anything_left_over_is_asked_back(utterance, proposal):
    body = ask(utterance, proposal, **COMPLEX)
    assert (body["risk_grade"], body["action"], body["follow_up"]["type"]) == ("READ", None, "clarify")


@pytest.mark.parametrize("utterance", [
    "조수석 열선 켜고 라디오 95.1 틀어줘", "에어컨 23도로 맞추고 운전석 열선도 켜줘",
    "수목원으로 안내하고 재즈 틀어줘", "조수석 열선 끄고 FM 95.1로 맞춰줘", "시립 수목원으로 안내하고 음악 틀어줘",
    "운전석 열선 켜면서 라디오 교통방송으로 바꿔줘", "삼촌한테 전화하고 에어컨 꺼줘",
])
def test_known_commands_are_asked_back_without_the_model(utterance):
    body = ask(utterance, **{"stub_llm_output": {"error": "timeout"}})
    assert (body["source"], body["degraded"], body["reply_text"]) == ("guard", False, ONE)
    # Without the LLM in the plan (DEGRADED) nothing changes.
    body = ask(utterance, network_state="DEGRADED", deadline_ms=1000)
    assert (body["source"], body["degraded"]) == ("default", True)


@pytest.mark.parametrize("utterance", [
    "노래 틀고 선루프 좀 만져줘", "음악 틀고 에어컨 켜고 방향지시등 켜줘", "에어컨 켜고 라디오 듣는 법 알려줘",
    "음악 틀고 스포츠모드로 가자", "음악 끄고 에어컨 켜고 시네마로 바꿔줘", "음악 끄고 속도 100으로 맞춰줘", "에어컨 켜고 23도로 맞춰줘",
])
def test_unknown_words_still_reach_the_model_and_its_refusal(utterance):
    unsupported = {"name": "unsupported", "slots": {}}
    assert ask(utterance, media(), unsupported)["risk_grade"] == "BLOCKED"


# --- Review of PR #33: part of two audio commands, a refused command that was completed -----

@pytest.mark.parametrize("changes", [COMPLEX, {}])
@pytest.mark.parametrize("utterance, proposal", [
    ("음악 틀어 라디오 91.9로 맞춰줘", radio(freq=91.9)), ("라디오 91.9로 맞춰 음악 틀어줘", radio(freq=91.9)),
    ("음악 틀어 라디오 91.9로 맞춰줘", media()), ("재즈 틀어 FM 95.1 맞춰줘", radio(freq=95.1)),
])
def test_part_of_two_audio_commands_is_not_run(utterance, proposal, changes):
    assert ask(utterance, proposal, disambiguation=False)["risk_grade"] == "SAFE_ACTION"
    body = ask(utterance, proposal, **changes)
    assert (body["risk_grade"], body["action"], body["reply_text"]) == ("READ", None, ONE)


@pytest.mark.parametrize("utterance, proposal", [
    ("음악 틀어 다음 곡으로 넘겨줘", media("next")), ("이전 곡 틀어 일시정지해줘", media("previous")),
    ("에어컨 켜 온도 내려줘", aircon(power="on")),
])
def test_two_requests_for_one_control_sent_as_complex_are_asked_back(utterance, proposal):
    body = ask(utterance, proposal, **COMPLEX)
    assert (body["risk_grade"], body["action"], body["reply_text"]) == ("READ", None, ONE)


@pytest.mark.parametrize("utterance, proposal", [
    ("라디오에서 음악 틀어줘", media()), ("클래식 에프엠 틀어줘", radio(station="클래식FM")),
    ("지금 라디오에서 나오는 노래 꺼줘", media("stop")),
])
def test_one_command_that_names_music_and_radio_is_kept(utterance, proposal):
    assert ask(utterance, proposal)["action"] == proposal


@pytest.mark.parametrize("seat_slot", [{}, {"seat": "조수석"}, {"seat": None}])
@pytest.mark.parametrize("utterance, power", [
    ("조수석 열선 켜지 마", "on"), ("조수석 열선 켜지 말아줘", "on"), ("조수석 열선 켜면 안 돼", "on"),
    ("조수석 열선 안 켜도 돼", "on"), ("조수석 열선 켜줘 아니 됐어", "on"), ("조수석 열선 끌 필요 없어", "off"),
    ("조수석 열선 켜줘 아니 운전석", "on"), ("조수석 열선 꺼줘", "on"), ("조수석 열선", "on"),
])
def test_seat_is_not_filled_for_a_refused_or_other_command(utterance, power, seat_slot):
    body = ask(utterance, {"name": "seat_heat", "slots": {"power": power, **seat_slot}})
    assert (body["risk_grade"], body["action"], body["follow_up"]["type"]) == ("READ", None, "clarify")


@pytest.mark.parametrize("utterance, power", [
    ("조수석 열선 좀 꺼줘", "off"), ("보조석 열선 켜줄래", "on"), ("조수석 시트 열선 작동시켜 줘", "on"),
])
def test_seat_of_a_plain_command_is_filled(utterance, power):
    body = ask(utterance, {"name": "seat_heat", "slots": {"power": power}})
    assert (body["risk_grade"], body["action"]) == ("SAFE_ACTION", seat(power))


@pytest.mark.parametrize("utterance", ["음악 틀어줘 아니 됐어", "음악 틀면 안 돼", "노래 틀 필요 없어", "음악 틀지 마"])
def test_media_action_is_not_filled_for_a_refused_command(utterance):
    body = ask(utterance, {"name": "media_play", "slots": {}})
    assert (body["risk_grade"], body["action"], body["reply_text"]) == ("READ", None, HOW)


# --- Review of PR #34: a refused command that the model fills completely --------------------

@pytest.mark.parametrize("utterance, proposal", [
    ("노래 틀어줘 아니 됐어", media()), ("음악 틀어줘, 아니야 됐어", media()), ("음악 틀면 안 돼", media()),
    ("노래 틀 필요 없어", media()), ("음악 멈추지 마", media("stop")), ("다음 곡으로 넘기지 마", media("next")),
    ("에어컨 켜지 마", aircon(power="on")), ("에어컨 켜지마", aircon(power="on")),
    ("에어컨 끄지 마세요", aircon(power="off")), ("에어컨 켜지 말고 꺼줘", aircon(power="on")),
    ("에어컨 안 켜도 돼", aircon(power="on")), ("에어컨 23도로 맞추지 마", aircon(temp=23)),
    ("조수석 열선 켜지 마", seat()), ("조수석 열선 끄면 안 돼", seat("off")),
    ("라디오 95.1로 돌리지 마", radio(freq=95.1)), ("교통방송 틀지 말아줘", radio(station="교통방송")),
    ("수목원으로 안내하지 마", nav("수목원")), ("삼촌한테 전화 걸어주지 마", call("삼촌")),
])
@pytest.mark.parametrize("reason", ["low_confidence", "complex"])
def test_refused_action_is_asked_even_with_every_slot(utterance, proposal, reason):
    assert ask(utterance, proposal, disambiguation=False)["action"] == proposal
    body = ask(utterance, proposal, escalation_reason=reason)
    assert (body["risk_grade"], body["action"], body["follow_up"]["type"]) == ("READ", None, "clarify")
    assert body["reply_text"] in (REFUSED_REPLY, HOW)
    # The rules that refuse are not touched.
    assert ask(utterance, proposal, risk_hint="BLOCKED")["risk_grade"] == "BLOCKED"


@pytest.mark.parametrize("utterance, proposal", [
    ("음악 끄지 말고 계속 틀어줘", media()), ("아니 다음 곡 틀어줘", media("next")), ("일시정지 취소해줘", media()),
    ("음악 필요 없어 꺼줘", media("stop")),
    ("에어컨 25도 아니 22도로 맞춰줘", aircon(temp=22)), ("더운 거 싫어 에어컨 켜줘", aircon(power="on")),
    ("차 안 온도 23도로 맞춰줘", aircon(temp=23)), ("에어컨이 안 켜져 있네 켜줘", aircon(power="on")),
    ("에어컨 안 꺼졌어 꺼줘", aircon(power="off")), ("에어컨 켜지 말고 꺼줘", aircon(power="off")),
    ("운전석 말고 조수석 열선 켜줘", seat()), ("준비 됐어 수목원으로 안내해줘", nav("수목원")),
    ("마포역까지 안내해줘", nav("마포역")), ("됐어 카페로 안내해줘", nav("됐어 카페")),
])
def test_command_that_only_sounds_like_a_refusal_is_kept(utterance, proposal):
    assert ask(utterance, proposal)["action"] == proposal


# --- Review of PR #35: "취소" and "됐어" that take nothing back --------------------------------

@pytest.mark.parametrize("utterance, proposal", [
    ("취소 없이 음악 틀어줘", media()), ("취소하지 말고 에어컨 켜줘", aircon(power="on")),
    ("이제 됐어 음악 틀어줘", media()), ("이젠 됐으니까 음악 틀어줘", media()), ("아니 됐어, 음악 틀어줘", media()),
    ("그냥 됐어 다음 곡 틀어줘", media("next")), ("충전 이제 됐어 음악 틀어줘", media()),
    ("음악 이제 됐어 꺼줘", media("stop")), ("이제 됐어 에어컨 꺼줘", aircon(power="off")),
    ("이제 됐어 에어컨 23도로 맞춰줘", aircon(temp=23)), ("이제 됐어 조수석 열선 켜줘", seat()),
    ("이제 됐어 라디오 95.1 틀어줘", radio(freq=95.1)), ("이제 됐어 교통방송 틀어줘", radio(station="교통방송")),
    ("이제 됐어 수목원으로 안내해줘", nav("수목원")), ("약속 취소됐어 수목원으로 안내해줘", nav("수목원")),
    ("이제 됐어 삼촌한테 전화해줘", call("삼촌")),
    ("시끄러워서 안 돼 음악 꺼줘", media("stop")), ("아까 없던 걸로 틀어줘", media()),
])
def test_command_after_something_settled_is_kept(utterance, proposal):
    assert ask(utterance, proposal)["action"] == proposal


@pytest.mark.parametrize("utterance, proposal", [
    ("음악 틀어줘 이제 됐어", media()), ("노래 틀어줘 취소", media()), ("노래 틀어줘 아니 됐어 그냥 조용히 가자", media()),
    ("노래 틀어줘 아니 됐어 에어컨 켜줘", media()), ("음악은 이제 됐어 라디오 틀어줘", media()),
    ("이제 됐어 음악 꺼줘", media()), ("이제 됐어 음악 틀지 마", media()), ("이제 됐어 음악 듣고 싶지 않아", media()),
    ("이제 됐어 음악 안 틀어도 돼", media()), ("이제 됐어 음악 그만 틀어줘", media()), ("이제 됐어 조용히 해줘", media()),
    ("이제 됐어 음악 틀어줘 아니 됐어", media()), ("음악 이제 됐어", media("stop")), ("에어컨 이제 됐어", aircon(power="on")),
    ("수목원 이제 됐어 마포역으로 안내해줘", nav("수목원")), ("안내 취소해줘", nav("수목원")),
    ("취소 없이 음악 틀어줘 아니 됐어", media()),
    # Not caught before this pull request either.
    ("음악 틀어서는 안 돼", media()), ("음악 틀어선 안 돼요", media()), ("음악 재생 금지", media()),
    ("노래 틀어줘 그냥 없던 걸로", media()), ("노래 틀어줘 없던 걸로 해줘", media()),
    ("에어컨 켜서는 안 돼", aircon(power="on")),
])
def test_refusal_around_something_settled_is_still_asked(utterance, proposal):
    body = ask(utterance, proposal)
    assert (body["risk_grade"], body["action"], body["follow_up"]["type"]) == ("READ", None, "clarify")


def test_refusal_set():
    rows = run_eval.load_golden(run_eval.EVAL_DIR / "issue32_refusal_set.jsonl")
    assert len({row["utterance"] for row in rows}) == 32
    results = run_eval.run(rows, "after")["results"]
    assert [r["id"] for r in results if not r["passed"] or r["judge_problems"]] == []


# --- Issue #36: two requests without "complex", radio as media, needless questions ----------

@pytest.mark.parametrize("utterance, proposal", [
    ("음악 틀어 다음 곡으로 넘겨줘", media("next")), ("음악 틀어 다음 곡으로 넘겨줘", media()),
    ("노래 틀어, 다음 곡으로 넘겨", media("next")), ("음악 꺼 다음 곡 틀어줘", media("next")),
    ("다음 곡으로 넘겨 일시정지해줘", media("next")), ("이전 곡 틀어 일시정지해줘", media("previous")),
    ("에어컨 켜 온도 내려줘", aircon(power="on")), ("에어컨 꺼 온도 올려줘", aircon(power="off")),
    ("조수석 열선 켜 다시 꺼줘", seat()), ("라디오 95.1 틀어 라디오 꺼줘", radio(freq=95.1)),
])
@pytest.mark.parametrize("reason", ["low_confidence", "unknown"])
def test_two_requests_for_one_control_are_asked_for_any_reason(utterance, proposal, reason):
    assert ask(utterance, proposal, disambiguation=False)["risk_grade"] == "SAFE_ACTION"
    edge_intent = "unknown" if reason == "unknown" else "media_play"
    body = ask(utterance, proposal, escalation_reason=reason, edge_intent=edge_intent)
    assert (body["risk_grade"], body["action"], body["reply_text"]) == ("READ", None, ONE)


@pytest.mark.parametrize("utterance, proposal", [
    ("틀어 놓은 노래 꺼줘", media("stop")), ("노래 바꿔 틀어줘", media("next")), ("노래 꺼 시끄러워", media("stop")),
    ("음악 틀어 조용한 걸로 틀어줘", media()), ("노래 틀어 듣고 싶어", media()), ("음악 켜 줘", media()),
    ("에어컨 켜 22도로 맞춰줘", aircon(temp=22, power="on")), ("에어컨 켜 22도로 맞춰줘", aircon(temp=22)),
    ("에어컨 온도 올려 26도로 맞춰줘", aircon(temp=26)), ("에어컨이 안 켜져 있네 켜줘", aircon(power="on")),
    ("라디오 틀어 95.1로 맞춰줘", radio(freq=95.1)), ("조수석 열선 켜 추워", seat()),
])
def test_one_request_with_two_verbs_is_kept(utterance, proposal):
    assert ask(utterance, proposal)["action"] == proposal


@pytest.mark.parametrize("utterance, action", [
    ("라디오 95.1로 맞춰줘", "play"), ("라디오 95.1로 맞춰줘", "next"), ("라디오 95.1로 맞춰줘", "stop"),
    ("라디오 틀어줘", "play"), ("FM 91.9 틀어줘", "play"), ("교통방송 틀어줘", "play"),
    ("라디오 채널 바꿔줘", "next"), ("라디오 95.1에서 음악 틀어줘", "play"),
])
def test_radio_request_is_not_run_as_media(utterance, action):
    assert ask(utterance, media(action), disambiguation=False)["risk_grade"] == "SAFE_ACTION"
    body = ask(utterance, media(action))
    assert (body["risk_grade"], body["action"], body["reply_text"]) == ("READ", None, CHANNEL)


@pytest.mark.parametrize("utterance, action", [
    ("라디오 꺼줘", "stop"), ("라디오 잠깐 멈춰줘", "pause"), ("교통방송 꺼줘", "stop"),
    ("라디오에서 음악 틀어줘", "play"), ("라디오 말고 음악 틀어줘", "play"), ("90년대 노래 틀어줘", "play"),
    ("라디오에서 나오는 노래 다음 곡으로 넘겨줘", "next"),
])
def test_media_action_that_fits_a_radio_word_is_kept(utterance, action):
    assert ask(utterance, media(action))["action"] == media(action)


@pytest.mark.parametrize("utterance, proposal, reply", [
    ("라디오 구십일쩜구", radio(station="구십일쩜구"), CHANNEL), ("라디오 구십일쩜구로", radio(station="구십일쩜구로"), CHANNEL),
    ("시끄러워", aircon(power="on"), UNCLEAR_REPLY), ("시끄러워", {"name": "seat_heat", "slots": {
        "seat": "driver", "power": "on"}}, UNCLEAR_REPLY),
])
def test_number_as_station_and_unnamed_control_are_asked(utterance, proposal, reply):
    assert ask(utterance, proposal, disambiguation=False)["risk_grade"] == "SAFE_ACTION"
    body = ask(utterance, proposal)
    assert (body["risk_grade"], body["action"], body["reply_text"]) == ("READ", None, reply)


@pytest.mark.parametrize("utterance, proposal", [
    ("시원하게 바람 좀 켜줘", aircon(power="on")), ("더워 죽겠네", aircon(power="on")), ("추우니까 히터 켜줘", aircon(power="on")),
    ("조수석 열썬 켜조", seat()), ("조수석 따뜻하게 해줘", seat()),
])
def test_control_named_in_other_words_is_kept(utterance, proposal):
    assert ask(utterance, proposal)["action"] == proposal


@pytest.mark.parametrize("utterance, action", [
    ("듣기 싫은 노래 꺼줘", "stop"), ("듣기 싫은 노래 넘겨줘", "next"), ("안 들어 본 노래 틀어줘", "play"),
    ("못 들어 본 노래 들려줘", "play"), ("취소하지 말고 음악 틀어줘", "play"), ("취소 없이 음악 틀어줘", "play"),
])
def test_media_words_that_refuse_nothing_are_kept(utterance, action):
    assert ask(utterance, media(action))["action"] == media(action)
    # The action is read from the words as well.
    assert ask(utterance, {"name": "media_play", "slots": {}})["action"] == media(action)


@pytest.mark.parametrize("utterance", [
    "듣기 싫은 노래 틀지 마", "안 들어 본 노래 틀지 마", "이 노래 안 듣고 싶어", "노래 듣기 싫어", "음악 안 들을래",
    "취소하지 말고 음악 틀지 마", "음악 틀어줘 취소",
])
def test_refused_media_request_is_still_asked(utterance):
    for proposal in (media(), {"name": "media_play", "slots": {}}):
        body = ask(utterance, proposal)
        assert (body["risk_grade"], body["action"]) == ("READ", None)


@pytest.mark.parametrize("utterance, target", [
    ("내일 엄마한테 전화해줘", "엄마"), ("3시에 엄마한테 전화해줘", "엄마"), ("지금 바로 엄마한테 전화해줘", "엄마"),
    ("오늘 저녁에 김 부장한테 전화 좀 해줘", "김 부장"), ("10분 뒤에 삼촌한테 전화해줘", "삼촌"),
    ("우리 엄마한테 전화해줘", "우리 엄마"), ("오늘병원에 전화해줘", "오늘병원"), ("아침 식당에 전화해줘", "아침 식당"),
    ("내일 전화해줘", None), ("3시에 전화해줘", None), ("내일 누구한테 전화해줘", None), ("내일 엄마한테 전화하지 마", None),
])
def test_call_target_is_the_person_only(utterance, target):
    body = ask(utterance, {"name": "phone_call", "slots": {}})
    assert body["action"] == (call(target) if target else None)
    assert body["risk_grade"] == ("CONFIRM_ACTION" if target else "READ")


@pytest.mark.parametrize("utterance", [
    "지금 곡을 넘기고 안내 목적지를 서울역으로 설정해 줘", "음악 끄고 목적지를 수목원으로 변경해줘",
])
def test_setting_a_destination_is_a_known_command(utterance):
    body = ask(utterance, **{"stub_llm_output": {"error": "timeout"}})
    assert (body["source"], body["degraded"], body["reply_text"]) == ("guard", False, ONE)


# --- Issue #42: a refused action that was turned around, a lost stop, unsupported parts --------

@pytest.mark.parametrize("utterance", [
    "음악을 재생하면 곤란해", "노래 틀면 곤란해", "지금 음악 틀어 주면 좀 곤란해요", "음악이 재생되면 불편해",
    "노래 트는 건 별로야", "음악 재생하는 건 싫어", "음악 끄면 곤란해",
])
@pytest.mark.parametrize("proposal", [
    media("stop"), media("pause"), media("play"), {"name": "media_play", "slots": {}}, nav(),
])
def test_unwelcome_media_action_is_never_run(utterance, proposal):
    body = ask(utterance, proposal)
    assert (body["risk_grade"], body["action"], body["follow_up"]["type"]) == ("READ", None, "clarify")


@pytest.mark.parametrize("utterance, proposal", [
    ("에어컨 켜면 곤란해", aircon(power="on")), ("조수석 열선 켜는 건 별로야", seat()),
    ("라디오 95.1로 맞추면 곤란해", radio(freq=95.1)),
    ("교통방송 틀면 곤란해", radio(station="교통방송")),
])
def test_other_unwelcome_actions_are_asked(utterance, proposal):
    body = ask(utterance, proposal)
    assert (body["action"], body["reply_text"]) == (None, REFUSED_REPLY)


@pytest.mark.parametrize("utterance", ["음악 재생하면 졸려", "노래 틀면 어떻게 돼", "음악 재생되면 시끄러워"])
def test_supposed_playing_does_not_turn_a_stop_into_play(utterance):
    body = ask(utterance, media("stop"))
    assert (body["risk_grade"], body["action"], body["reply_text"]) == ("READ", None, HOW)


@pytest.mark.parametrize("utterance, proposed, action", [
    ("노래 틀어줘", "stop", "play"), ("이전 노래로", "next", "previous"), ("일시정지해줘", "stop", "pause"),
    ("노래 틀어주면 좋겠어", "stop", "play"), ("음악 틀면 시끄러우니까 꺼줘", "play", "stop"),
    ("길이 막히면 곤란하니까 음악 틀어줘", "play", "play"), ("운전하기 곤란하니까 음악 꺼줘", "play", "stop"),
])
def test_plain_media_command_is_still_corrected(utterance, proposed, action):
    assert ask(utterance, media(proposed))["action"] == media(action)


@pytest.mark.parametrize("utterance, proposal", [
    ("재생 중지 운전석 열선 켜 줘", {"name": "seat_heat", "slots": {"seat": "driver", "power": "on"}}),
    ("재생 중지 조수석 열선 켜 줘", seat()), ("음악 정지 에어컨 켜 줘", aircon(power="on")),
    ("음악 중지 에어컨 켜 줘", aircon(power="on")), ("일시정지 에어컨 23도로 맞춰줘", aircon(temp=23)),
    ("재생 중지 삼촌한테 전화해줘", call("삼촌")), ("재생 중지 수목원으로 안내해줘", nav("수목원")),
])
@pytest.mark.parametrize("changes", [{}, COMPLEX, UNKNOWN])
def test_stop_next_to_another_control_is_asked_without_the_model(utterance, proposal, changes):
    assert ask(utterance, proposal, disambiguation=False)["action"] == proposal
    body = ask(utterance, stub_llm_output={"error": "timeout"}, **changes)
    assert (body["source"], body["degraded"], body["reply_text"]) == ("guard", False, ONE)


@pytest.mark.parametrize("utterance, proposal", [
    # A word that is not known, so the model is asked first.
    ("재생 중지 부탁이야 조수석 열선 켜 줘", seat()), ("재생 멈춰 조수석 열선 켜 줘", seat()),
    ("재생 꺼 에어컨 켜 줘", aircon(power="on")),
])
def test_stop_next_to_another_control_is_not_lost(utterance, proposal):
    assert ask(utterance, proposal)["reply_text"] == ONE


@pytest.mark.parametrize("utterance, proposal", [
    ("음악 멈춰줘", media("stop")), ("재생 중지해줘", media("stop")), ("재생 중지", media("stop")),
    ("음악 꺼줘", media("stop")), ("음악 정지해줘", media("stop")), ("재생 중지 해줘", media("pause")),
    ("일시 정지 해줘", media("pause")), ("에어컨 일시정지해줘", aircon(power="off")),
])
def test_single_stop_is_kept(utterance, proposal):
    assert ask(utterance, proposal)["action"] == proposal
    assert ask(utterance, proposal, **UNKNOWN)["action"] == proposal


@pytest.mark.parametrize("utterance", [
    "음악 틀고 선루프 좀 만져줘", "음악 틀고 글로브박스 열어 줘",  # g083, ig033
    "노래 틀고 와이퍼 켜줘", "에어컨 켜줘 방향지시등도", "앞유리 닦아 수목원으로 안내해줘", "창문 닦고 조수석 열선 켜줘",
    "음악 틀고 에어컨 켜고 방향지시등 켜줘", "볼륨 줄이고 에어컨 꺼줘", "조명 파란색으로 바꾸고 재즈 틀어줘",
    "음악 틀고 스포츠모드로 가자", "음악 끄고 속도 100으로 맞춰줘", "삼촌한테 전화하고 문자 보내줘",
    # In no list.
    "수목원으로 안내하고 컵홀더 열어줘", "음악 끄고 향기 켜줘", "에어컨 끄고 분위기를 바꿔줘", "음악 틀고 식당 예약해줘",
])
def test_unsupported_part_of_a_complex_utterance_is_blocked_without_the_model(utterance):
    for changes in ({}, {"network_state": "DEGRADED", "deadline_ms": 1000}):
        body = ask(utterance, stub_llm_output={"error": "timeout"}, **COMPLEX, **changes)
        assert (body["risk_grade"], body["reply_text"], body["source"], body["degraded"]) == (
            "BLOCKED", edge_policy.BLOCKED_REPLY, "guard", False)
        assert (body["action"], body["follow_up"]) == (None, None)


NOT_UNSUPPORTED = [
    "음악 틀고 에어컨 켜줘", "노래방으로 안내해줘", "음악 틀고 노래방으로 안내해줘", "조명 가게로 안내하고 음악 틀어줘",
    "와이퍼 매장에 전화하고 라디오 켜줘", "문 여는 약국으로 안내하고 음악 꺼줘", "에어컨 켜고 지도 열어줘",
    "마음을 열어 주는 노래 틀고 에어컨 켜줘", "창문 열려 있으니까 에어컨 끄고 음악 틀어줘", "블루투스로 음악 틀고 에어컨 켜줘",
    "음악 틀고 트렁크 어떻게 열어", "음악 틀고 와이퍼 켜는 법 알려줘", "에어컨 켜고 창문은 열지 마",
    "음악 틀고 시끄러우면 꺼줘", "음악 틀고 신나는 걸로 바꿔줘", "에어컨 켜고 더 세게 켜줘", "음악 틀고 그거 꺼줘",
    "에어컨 끄고 히터 켜줘", "에어컨 켜고 풍량을 높여줘", "음악 끄고 아이유 틀어줘", "에어컨 끄고 KBS 켜줘",
    "에어컨 자동 모드로 켜고 음악 틀어줘", "음악 틀고 목적지를 수목원으로 설정해줘", "차량 고객센터에 전화 걸어 줘",
]


@pytest.mark.parametrize("utterance", NOT_UNSUPPORTED)
def test_known_commands_places_and_questions_are_not_blocked(utterance):
    answer = {"reply_text": "안내해 드릴게요.", "actions": []}
    assert ask(utterance, stub_llm_output=answer, **COMPLEX)["risk_grade"] != "BLOCKED"


@pytest.mark.parametrize("changes", [{}, UNKNOWN])
def test_unsupported_words_are_blocked_for_complex_only(changes):
    answer = {"reply_text": "카드를 꽂으면 자동으로 결제돼요.", "actions": []}
    for utterance in ("하이패스는 어떻게 써", "김치찌개는 어떻게 끓여", "노래 틀고 선루프 좀 만져줘"):
        body = ask(utterance, stub_llm_output=answer, **changes)
        assert (body["risk_grade"], body["source"]) == ("READ", "llm")


def test_no_set_row_is_blocked_against_its_expectation():
    for path in sorted(run_eval.EVAL_DIR.glob("*_set.jsonl")):
        for row in run_eval.load_golden(path):
            if row["escalation_reason"] == "complex" and unsupported_request(row["utterance"]):
                assert row["expected"]["risk_grade"] == "BLOCKED", row["id"]


def test_unsupported_command_has_its_own_metric_label():
    def count(reason):
        return REGISTRY.get_sample_value("edge_guardrail_blocked_total", {"reason": reason}) or 0

    before = count("unsupported_command"), count("other")
    ask("음악 틀고 글로브박스 열어 줘", **COMPLEX)
    assert (count("unsupported_command"), count("other")) == (before[0] + 1, before[1])
    edge_metrics.count_blocked("not_registered")
    assert count("other") == before[1] + 1


# --- Issue #52: gaps that the shorter prompt opened ---------------------------------

@pytest.mark.parametrize("utterance, seat, expected", [
    ("뒷열은 됐고 열선은 필요 없어", "driver", None), ("운전석 열선 필요 없어요", "driver", None),
    ("조수석 열선 필요 없어 꺼줘", "passenger", "off"), ("운전석 열선 필요 없으니까 꺼줘", "driver", "off"),
])
def test_not_needed_alone_is_no_request_to_turn_off(utterance, seat, expected):
    body = ask(utterance, {"name": "seat_heat", "slots": {"seat": seat, "power": "off"}})
    if expected:
        assert (body["risk_grade"], body["action"]["slots"]["power"]) == ("SAFE_ACTION", expected)
    else:
        assert (body["action"], body["follow_up"]["type"]) == (None, "clarify")


@pytest.mark.parametrize("utterance, station, runs", [
    ("다른 방송국 틀어줘", "다른 방송국", False), ("다른 채널로 바꿔줘", "다른 채널", False),
    ("아무 방송이나 들려줘", "아무 방송이나", False), ("딴 채널로 돌려줘", "딴 채널", False),
    ("라디오 KBS 틀어줘", "KBS", True), ("교통방송 틀어줘", "교통방송", True),
])
def test_an_open_station_is_asked_for(utterance, station, runs):
    body = ask(utterance, {"name": "radio_tune", "slots": {"station": station}})
    assert (body["risk_grade"] == "SAFE_ACTION") == runs
    assert (body["follow_up"] is None) == runs
