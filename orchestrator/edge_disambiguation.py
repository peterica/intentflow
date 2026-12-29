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
from orchestrator.edge_utterance import (
    call_target, control_named, defrost_named, fan_level_lost, fan_level_named, fan_not_aircon, media_actions, media_only_supposed, media_retracted,
    only_known_commands, radio_not_media, request_refused, requested_numbers, seat_to_fill, several_commands,
    single_command, station_requested
)

MIXED_REPLY = "음악과 길 안내 중에 무엇을 먼저 할까요?"
UNCLEAR_REPLY = "무엇을 할까요? 원하시는 동작을 다시 말씀해 주세요."
REFUSED_REPLY = "하지 말라는 말씀인가요? 원하시는 동작을 다시 말씀해 주세요."

# Not "노래방", "음악당", "음악 학원" and the like: those are places.
_MEDIA_NOUN = re.compile(
    r"(?:음악|노래|뮤직)(?!당|회|실|관|방|홀|대|\s*(?:학원|학교|대학|감상실|축제|공원|분수|박물관|카페|주점))"
    # Not "계곡", "작곡" or "곡성".
    r"|(?:(?<![가-힣])|다음|이전|앞|이번|신|명|인기|추천|애창)곡(?:을|으로|좀|만)?(?=\s|$|[.,!?])"
    r"|(?:다음|이전)\s?꼭(?=\s)|재생\s*(?:해|시켜|하[고면]|좀)|일시\s*정지|플레이\s*리스트|스킵|건너\s*뛰"
    r"|(?:재즈|클래식|발라드|팝송|힙합|트로트)(?=\s*(?:을|를|좀|도)?\s*(?:틀|들려|들으|듣|켜|재생))"
)
_RADIO = re.compile(r"라디오")
_NAVIGATION = re.compile(
    r"안내|지도|네비|내비|경로|목적지|길\s*찾|가는\s*길|(?<!끝)까지"
    r"|(?<!노래)(?<!곡으)(?<!다음으)(?<!이전으)로\s*(?:가(?=줘|자|고|는|요|\s|$|[.,!?])|출발|데려)"
)


def _complete(utterance: str, proposal: dict[str, Any]) -> dict[str, Any]:
    """Fill a slot the model left out or wrote in Korean, if the utterance states it."""
    name, slots = proposal["name"], proposal["slots"]
    if name == "phone_call" and not slots.get("target"):  # always confirmed by the driver
        key, value = "target", call_target(utterance)
    elif name == "seat_heat" and slots.get("seat") not in ("driver", "passenger"):
        key, value = "seat", seat_to_fill(utterance, slots.get("power"))
    elif name == "fan_set" and slots.get("level") not in (1, 2, 3, 4, 5, "auto"):  # also "3"
        key, value = "level", fan_level_named(utterance)
    elif name == "defrost_set":
        # Only what is missing: question_action compares the rest with the words.
        position, power = defrost_named(utterance)
        filled = {"position": position, "power": power}
        filled = {k: v for k, v in filled.items() if v and slots.get(k) is None}
        return {"name": name, "slots": {**slots, **filled}} if filled else proposal
    elif name == "aircon_set" and fan_not_aircon(utterance):
        # "바람 세게 해줘" is no request to switch the air conditioner on.
        level = fan_level_named(utterance)
        return {"name": "fan_set", "slots": {"level": level} if level else {}}
    else:
        return proposal
    return {"name": name, "slots": {**slots, key: value}} if value else proposal


def correct(
    utterance: str, proposals: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], Optional[Decision], Optional[str]]:
    """
    Check a single proposal against the words of the utterance.

    Returns:
        (proposals, decision, change). `decision` is set if the driver should be
        asked instead. `change` is "corrected", "clarified" or None.
    """
    if len(proposals) != 1:
        return proposals, None, None
    proposal = proposals[0]
    if proposal["name"] not in ("nav_destination", "media_play"):
        completed = _complete(utterance, proposal)
        return [completed], None, None if completed is proposal else "corrected"

    is_media = proposal["name"] == "media_play"
    radio = _RADIO.search(utterance)
    named = radio or _MEDIA_NOUN.search(utterance)
    actions = media_actions(utterance)
    if _NAVIGATION.search(utterance):
        if not named or actions == ():
            # "노래 교실로 안내해줘": the media word belongs to the place
            return proposals, None, None
        # Two commands but one proposal: the other one would be lost.
        return proposals, clarify(MIXED_REPLY, "media_nav_mixed"), "clarified"
    if is_media:
        action = proposal["slots"].get("action")
        # Without a media word an empty action stays a question: "불 꺼줘" stops no music.
        # So does a station without its name.
        if radio or actions == () or actions and action in actions or not (named or action):
            return proposals, None, None
    elif not named:
        return proposals, None, None
    elif radio:  # a station is needed and must not be guessed
        return proposals, clarify(CLARIFY_REPLIES["radio_tune"], "media_nav_unclear"), "clarified"
    # The model's own action was kept above, and question_action checks it for a refusal. One
    # that is read from the words needs plain words.
    if not actions or not named or media_retracted(utterance) or media_only_supposed(utterance):
        reason = "media_action_unclear" if is_media else "media_nav_unclear"
        return proposals, clarify(CLARIFY_REPLIES["media_play"], reason), "clarified"
    return [{"name": "media_play", "slots": {"action": actions[0]}}], None, "corrected"


def ask_without_model(utterance: str) -> Optional[Decision]:
    """
    The question for two or more known commands, or None.

    No answer of the model could lead to an action here, and it often takes longer than
    the limit to write several actions (docs/PHASE7_MEDIA_CLARIFY.md).
    """
    if only_known_commands(utterance):
        return clarify(ONE_AT_A_TIME_REPLY, "several_commands")
    return None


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
    if request_refused(utterance, action.name, action.slots):
        # The model often answers "켜지 마" with the very action that is refused.
        reason, reply = "request_refused", REFUSED_REPLY
    elif escalation_reason == "complex" and not single_command(utterance, action.name, action.slots):
        # Most likely one of several commands was lost. The edge also sends "complex" if it
        # could not read the slots of a single command (contract 3.1). Those pass only if
        # every word belongs to the action, and the checks below still apply.
        reason, reply = "complex_single_action", ONE_AT_A_TIME_REPLY
    elif _NAVIGATION.search(utterance) and (
        action.name == "media_play"
        or action.name == "radio_tune" and not re.search(r"라디오|방송|채널|주파수", utterance)
    ):
        reason, reply = "nav_as_media", CLARIFY_REPLIES["nav_destination"]
    elif several_commands(utterance, action.name, action.slots):
        # The edge may send two commands with another reason than "complex".
        reason, reply = "command_lost", ONE_AT_A_TIME_REPLY
    elif action.name == "media_play" and radio_not_media(utterance, action.slots["action"]):
        reason, reply = "radio_as_media", CLARIFY_REPLIES["radio_tune"]
    elif "temp" not in action.slots and not control_named(utterance, action.name):
        # "시끄러워" is no request for the air conditioner. A temperature is checked below.
        reason, reply = "control_not_named", UNCLEAR_REPLY
    elif action.name in ("aircon_set", "radio_tune"):
        slot = "temp" if action.name == "aircon_set" else "freq"
        if slot in action.slots:
            if requested_numbers(utterance, slot) != {float(action.slots[slot])}:
                reason = "number_not_requested"
        elif "station" in action.slots:
            if not station_requested(utterance, action.slots["station"]):
                reason = "station_not_requested"
        reply = CLARIFY_REPLIES[action.name]
        if reason is None and action.name == "aircon_set" and fan_level_lost(utterance):
            reason, reply = "command_lost", ONE_AT_A_TIME_REPLY
    elif action.name == "fan_set" and fan_level_named(utterance) != action.slots["level"]:
        reason, reply = "number_not_requested", CLARIFY_REPLIES["fan_set"]
    elif action.name == "defrost_set" and defrost_named(utterance) != (
        action.slots["position"], action.slots["power"]
    ):
        reason, reply = "defrost_not_requested", CLARIFY_REPLIES["defrost_set"]
    if reason is None:
        return decision, None
    return clarify(reply, reason, action.name), reason
