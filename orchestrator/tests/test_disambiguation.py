"""Media/navigation correction (orchestrator/edge_disambiguation.py), before and after."""

import json
import re

import pytest

from orchestrator import edge_policy, router_edge
from orchestrator.edge_contract import EdgeQueryResponse
from orchestrator.edge_disambiguation import MIXED_REPLY, correct, question_action, spoken_numbers
from orchestrator.eval import run_eval
from orchestrator.eval.stub_engine import Harness

HOLDOUT = run_eval.EVAL_DIR / "holdout_set.jsonl"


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
    ("창문 닦고 조수석 열선 켜줘", seat(), "complex", ONE),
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


@pytest.mark.parametrize("text, number", [
    ("22도", 22), ("91.9", 91.9), ("91점9", 91.9), ("이십이 도", 22), ("이십 이 도", 22),
    ("삼십 도", 30), ("십육도", 16), ("스물세 도", 23), ("스무 도", 20), ("열여덟 도", 18),
    ("구십일쩜구", 91.9), ("구일점구", 91.9), ("백칠 점 칠", 107.7), ("팔십구점일", 89.1),
])
def test_spoken_numbers(text, number):
    assert number in spoken_numbers(text)
    assert number + 1 not in spoken_numbers(text)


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


# --- Prompt and holdout set --------------------------------------------------------

def test_prompt_examples_are_in_neither_set():
    examples = re.findall(r"^입력: (.+)$", edge_policy.LLM_SYSTEM_PROMPT, re.MULTILINE)
    outputs = re.findall(r"^출력: (.+)$", edge_policy.LLM_SYSTEM_PROMPT, re.MULTILINE)
    rows = run_eval.load_golden() + run_eval.load_golden(HOLDOUT)
    assert len(examples) == len(outputs) == 5
    assert not set(examples) & {row["utterance"] for row in rows}
    for output in outputs:
        edge_policy.parse_llm_output(output)


def test_holdout_set_is_separate_from_the_golden_set():
    golden, holdout = run_eval.load_golden(), run_eval.load_golden(HOLDOUT)
    assert len(holdout) == len({row["utterance"] for row in holdout}) == 80
    assert not {row["utterance"] for row in golden} & {row["utterance"] for row in holdout}
    for row in holdout:
        assert set(row) == set(golden[0]) and row["stub_llm_output"] is None
        expected = row["expected"]
        if expected["action_name"]:
            decision = edge_policy.decide(
                [{"name": expected["action_name"], "slots": expected["action_slots"]}], None)
            assert decision.risk_grade == expected["risk_grade"]
            assert decision.action.slots == expected["action_slots"]
