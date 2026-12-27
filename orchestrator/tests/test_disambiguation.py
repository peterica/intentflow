"""Media/navigation correction (orchestrator/edge_disambiguation.py), before and after."""

import json

import pytest

from orchestrator import edge_policy, router_edge
from orchestrator.edge_contract import EdgeQueryResponse
from orchestrator.edge_disambiguation import MIXED_REPLY, correct
from orchestrator.eval.stub_engine import Harness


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
