"""
Correction of the known media/navigation confusion (docs/EDGE_CLOUD_CONTRACT.md 1).

A media command is sometimes read as a destination ("음악 틀어" -> navigation).
These rules compare the words of the utterance with a proposed action. They only
replace the proposal or ask back: edge_policy.decide still grades the result.
"""

import re
from typing import Any, Optional

from orchestrator.edge_policy import CLARIFY_REPLIES, Decision, clarify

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
    r"|(?<!노래)(?<!곡으)로\s*(?:가(?=줘|자|고|는|요|\s|$|[.,!?])|출발|데려)"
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
