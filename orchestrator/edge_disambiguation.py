"""
Checks of a proposed action against the words of the utterance.

`correct` runs before edge_policy.decide. It handles the known media/navigation
confusion (docs/EDGE_CLOUD_CONTRACT.md 1): a media command is sometimes read as a
destination ("음악 틀어" -> navigation). It only replaces the proposal or asks back,
and `decide` still grades the result.

`question_action` runs after `decide` and can only turn an action into a question
(docs/PHASE7_UNCONFIRMED_ACTIONS.md). A refusal is never touched, and nothing gets
an action or a lower grade here.
"""

import re
from typing import Any, Optional

from orchestrator.edge_policy import CLARIFY_REPLIES, ONE_AT_A_TIME_REPLY, Decision, clarify
from orchestrator.edge_utterance import requested_numbers, several_commands, station_requested

MIXED_REPLY = "음악과 길 안내 중에 무엇을 먼저 할까요?"

# Not "노래방", "음악당", "음악 학원" and the like: those are places.
_MEDIA_NOUN = re.compile(
    r"(?:음악|노래|뮤직)(?!당|회|실|관|방|홀|대|\s*(?:학원|학교|대학|감상실|축제|공원|분수|박물관|카페|주점))"
    r"|(?:다음|이전|앞|이번|신나는|조용한)\s?곡(?:을|으로|좀)?(?=\s|$|[.,!?])"
)
_RADIO = re.compile(r"라디오")
# The first match decides, so "다음 노래 틀어줘" is `next` and "일시정지" is not `stop`.
_MEDIA_ACTIONS = [(re.compile(pattern), action) for pattern, action in (
    (r"다음|넘겨|스킵|건너뛰", "next"),
    (r"이전|앞\s?곡", "previous"),
    (r"일시\s*정지|(?:잠깐|잠시)\s*(?:만\s*)?(?:멈|정지)", "pause"),
    (r"꺼|끄|정지|중지|멈춰|그만|스톱", "stop"),
    (r"틀|재생|들려|들으|듣|켜|켤|플레이", "play"),
)]
_NAVIGATION = re.compile(
    r"안내|지도|네비|내비|경로|목적지|길\s*찾|가는\s*길|(?<!끝)까지"
    r"|(?<!노래)(?<!곡으)(?<!다음으)(?<!이전으)로\s*(?:가(?=줘|자|고|는|요|\s|$|[.,!?])|출발|데려)"
)


def _media_action(utterance: str) -> Optional[str]:
    for pattern, action in _MEDIA_ACTIONS:
        if pattern.search(utterance):
            return action
    return None


def correct(
    utterance: str, proposals: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], Optional[Decision], Optional[str]]:
    """
    Check a single proposal against the words of the utterance.

    Returns:
        (proposals, decision, change). `decision` is set if the driver should be
        asked instead. `change` is "corrected", "clarified" or None.
    """
    if len(proposals) != 1 or proposals[0]["name"] not in ("nav_destination", "media_play"):
        return proposals, None, None
    radio = _RADIO.search(utterance)
    if not radio and not _MEDIA_NOUN.search(utterance):
        return proposals, None, None

    action = _media_action(utterance)
    if _NAVIGATION.search(utterance):
        if action is None:  # "노래 교실로 안내해줘": the media word belongs to the place
            return proposals, None, None
        # Two commands but one proposal: the other one would be lost.
        return proposals, clarify(MIXED_REPLY, "media_nav_mixed"), "clarified"
    if proposals[0]["name"] == "media_play":
        return proposals, None, None

    if radio:  # a station is needed and must not be guessed
        return proposals, clarify(CLARIFY_REPLIES["radio_tune"], "media_nav_unclear"), "clarified"
    if action is None:
        return proposals, clarify(CLARIFY_REPLIES["media_play"], "media_nav_unclear"), "clarified"
    return [{"name": "media_play", "slots": {"action": action}}], None, "corrected"


def question_action(
    utterance: str, escalation_reason: str, decision: Decision
) -> tuple[Decision, Optional[str]]:
    """
    Ask back instead of an action that does not fit the utterance.

    Returns:
        (decision, reason). The decision is unchanged and the reason None if the
        action fits, or if there is no action.
    """
    action = decision.action
    if action is None:
        return decision, None

    reason = reply = None
    if escalation_reason == "complex":
        # Most likely one of several commands was lost. The edge also sends "complex" if it
        # could not read the slots of a single command (contract 3.1), and nothing in the
        # request tells the two apart, so those are asked back too.
        reason, reply = "complex_single_action", ONE_AT_A_TIME_REPLY
    elif _NAVIGATION.search(utterance) and (
        action.name == "media_play"
        or action.name == "radio_tune" and not re.search(r"라디오|방송|채널|주파수", utterance)
    ):
        reason, reply = "nav_as_media", CLARIFY_REPLIES["nav_destination"]
    elif several_commands(utterance, action.name, action.slots):
        # The edge may send two commands with another reason than "complex".
        reason, reply = "command_lost", ONE_AT_A_TIME_REPLY
    elif action.name in ("aircon_set", "radio_tune"):
        slot = "temp" if action.name == "aircon_set" else "freq"
        if slot in action.slots:
            if requested_numbers(utterance, slot) != {float(action.slots[slot])}:
                reason = "number_not_requested"
        elif "station" in action.slots:
            if not station_requested(utterance, action.slots["station"]):
                reason = "station_not_requested"
        reply = CLARIFY_REPLIES[action.name]
    if reason is None:
        return decision, None
    return clarify(reply, reason, action.name), reason
