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


# --- Numbers said in the utterance -----------------------------------------------

_DIGITS = {char: value for value, char in enumerate("영일이삼사오육칠팔구")} | {"공": 0}
_UNITS = {"십": 10, "백": 100}
_NATIVE_TENS = {"열": 10, "스물": 20, "스무": 20, "서른": 30}
_NATIVE_ONES = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9}
_POINT = r"\s*(?:\.|점|쩜)\s*"
_SINO = "영공일이삼사오육칠팔구십백"
_ARABIC_NUMBER = re.compile(rf"(\d+)(?:{_POINT}(\d+))?")
_SINO_NUMBER = re.compile(rf"([{_SINO}]+)(?:{_POINT}([{_SINO[:-2]}]+))?")
_NATIVE_NUMBER = re.compile(
    rf"({'|'.join(_NATIVE_TENS)})\s*({'|'.join(_NATIVE_ONES)})?"
)


def _sino_value(word: str) -> int:
    """이십이 -> 22, 백칠 -> 107; without a unit, digit by digit: 구일 -> 91."""
    if not any(char in _UNITS for char in word):
        return int("".join(str(_DIGITS[char]) for char in word))
    total, digit = 0, None
    for char in word:
        if char in _UNITS:
            total += (1 if digit is None else digit) * _UNITS[char]
            digit = None
        else:
            digit = _DIGITS[char]
    return total + (digit or 0)


def spoken_numbers(utterance: str) -> set[float]:
    """
    Every number the words can stand for.

    Syllables such as 이 and 일 are also parts of other words, so the set can hold
    numbers nobody said. They are far below the ranges of the slots it is used for.
    """
    numbers = set()
    # "이십 이 도" is 22, but can also be 20 followed by another word.
    for text in {utterance, re.sub(r"(?<=[십백])\s+(?=[일이삼사오육칠팔구])", "", utterance)}:
        for whole, fraction in _ARABIC_NUMBER.findall(text):
            numbers.add(float(f"{whole}.{fraction or 0}"))
        for whole, fraction in _SINO_NUMBER.findall(text):
            decimals = "".join(str(_DIGITS[char]) for char in fraction) or "0"
            numbers.add(float(f"{_sino_value(whole)}.{decimals}"))
        for tens, ones in _NATIVE_NUMBER.findall(text):
            numbers.add(float(_NATIVE_TENS[tens] + _NATIVE_ONES.get(ones, 0)))
    return numbers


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
    else:
        slot = {"aircon_set": "temp", "radio_tune": "freq"}.get(action.name)
        if slot in action.slots and float(action.slots[slot]) not in spoken_numbers(utterance):
            reason, reply = "number_not_said", CLARIFY_REPLIES[action.name]
    if reason is None:
        return decision, None
    return clarify(reply, reason, action.name), reason
