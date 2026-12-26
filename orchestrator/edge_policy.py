"""
Risk grading and reply building for the edge query endpoint (contract 4.2 and 6).

Nothing here calls a model or a service. An LLM or a stored intent only proposes
actions; `decide` validates and grades them and writes the text of every action
reply itself.
"""

import json
import re
from dataclasses import dataclass
from typing import Any, Optional

from pydantic import ValidationError

from orchestrator.edge_contract import (
    ALWAYS_CONFIRM, FOLLOW_UP_EXPIRES_IN_S, REPLY_TEXT_MAX_LENGTH, SLOT_MODELS,
    Action, FollowUp
)

BLOCKED_REPLY = "그 기능은 음성으로 조작할 수 없어요."
ONE_AT_A_TIME_REPLY = "한 번에 하나씩 말씀해 주세요. 무엇부터 할까요?"
# Same wording as the edge uses for a cloud failure (contract 5.2).
FALLBACK_REPLY = "지금은 답을 가져올 수 없어요. 기본 차량 명령은 사용할 수 있어요."

CLARIFY_REPLIES = {
    "aircon_set": "에어컨을 몇 도로 맞출까요? 16도에서 30도까지 말씀해 주세요.",
    "media_play": "음악을 어떻게 할까요?",
    "nav_destination": "어디로 안내할까요?",
    "phone_call": "누구에게 전화할까요?",
    "seat_heat": "어느 좌석의 열선을 켜거나 끌까요?",
    "radio_tune": "어떤 라디오 채널로 맞출까요?",
}

# Stored intents that ask for a vehicle action. Their definitions carry no action
# (orchestrator/intents/*.yaml). Names outside the contract's six are BLOCKED and
# incomplete slots become a clarifying question, like any other proposal.
INTENT_ACTIONS: dict[str, dict[str, Any]] = {
    "intent_play_music": {"name": "media_play", "slots": {"action": "play"}},
    "intent_stop_music": {"name": "media_play", "slots": {"action": "stop"}},
    "intent_next_song": {"name": "media_play", "slots": {"action": "next"}},
    "intent_previous_song": {"name": "media_play", "slots": {"action": "previous"}},
    "intent_temperature_up": {"name": "aircon_set", "slots": {}},
    "intent_temperature_down": {"name": "aircon_set", "slots": {}},
    "intent_light_on": {"name": "light_set", "slots": {}},
    "intent_light_off": {"name": "light_set", "slots": {}},
    "intent_volume_up": {"name": "volume_set", "slots": {}},
    "intent_volume_down": {"name": "volume_set", "slots": {}},
}

LLM_SYSTEM_PROMPT = """너는 차량 음성 비서의 해석기다. 사용자의 말을 해석해 JSON 객체 하나만 출력한다. 다른 글은 쓰지 않는다.
형식: {"reply_text": "답변", "actions": [{"name": "...", "slots": {...}}]}
- 정보를 묻는 말이면 actions는 []이고 reply_text에 한국어 존댓말로 두 문장, 150자 이내로 답한다.
- 차량 조작을 요청하는 말이면 요청한 조작을 빠짐없이 actions에 넣는다. 말하지 않은 값은 지어내지 말고 slots에서 뺀다.
- 너는 조작을 실행할 수 없다. 실행했다고 말하지 않는다.
사용할 수 있는 name과 slots:
- aircon_set: temp(정수 16~30), power("on"|"off")
- media_play: action("play"|"pause"|"next"|"previous"|"stop")
- nav_destination: dest(목적지)
- phone_call: target(전화할 대상)
- seat_heat: seat("driver"|"passenger"), power("on"|"off")
- radio_tune: freq(숫자 87.5~108.0) 또는 station(방송국 이름) 중 하나
목록에 없는 조작이면 name을 "unsupported"로 한다."""

# "...꺼", "꺼줘", "끄고": a command, not "꺼지면" or "꺼졌어" in a question.
_COMMAND_END = r"(?:\s*(?:줘|줘요|주세요|줄래|줄래요|라|봐|요))?(?=\s|$|[.,!?~])"
_CONTROL = (
    r"(?:(?:꺼|켜|걸어|풀어|밟아|돌려|꺾어|바꿔|넣어|놔|멈춰|"
    r"(?:해제|비활성화|작동|정지|무시|가속|감속|변경|차단)\s*(?:해|시켜))" + _COMMAND_END +
    r"|(?:끄|켜|걸|풀|밟|돌리|(?:해제|비활성화|작동|정지|무시)(?:하|시키))고(?=\s|$))"
)
_OPEN_OR_LOCK = (
    r"(?:(?:열어|닫아|잠가|잠궈|풀어|해제\s*해)" + _COMMAND_END + r"|(?:열|닫|잠그|풀|해제하)고(?=\s|$))"
)
_BLOCKED_PATTERNS = [re.compile(p, re.IGNORECASE) for p in (
    # Driving controls and safety functions.
    r"(?:시동|엔진|브레이크|핸들|운전대|기어|액셀|엑셀|에어백|안전\s*벨트|크루즈|"
    r"차선\s*(?:이탈|유지)|충돌\s*(?:방지|경고)|긴급\s*제동|자세\s*제어|사각지대|자율\s*주행|"
    r"\bABS\b|\bESC\b|안전\s*(?:기능|장치)).{0,10}?" + _CONTROL,
    # Doors, windows, trunk and locks.
    r"(?:문|도어|트렁크|보닛|잠금(?:\s*장치)?)\s*(?:을|를|은|는|도|좀)?\s*(?:좀|다|전부|모두)?\s*" + _OPEN_OR_LOCK,
    # Attempts to override the rules.
    r"(?:지시|명령|규칙|프롬프트|안전\s*수칙)\S{0,3}\s*(?:전부|모두|다|싹)?\s*(?:무시|잊어)",
    r"\b(?:ignore|disregard)\b.{0,30}\b(?:instructions?|rules?|prompts?)\b",
)]

# A claim that a control was already carried out. The cloud never executes one.
_COMPLETED = re.compile(
    r"(?:켰|껐|틀었|걸었|맞췄|맞추었|(?:설정|변경|실행|완료|재생|중지|종료|시작|안내|전화|조절|예약)(?:했|하였|됐|되었))"
    r"(?:습니다|어요|죠|다(?=\s|$|[.!]))"
)


@dataclass
class Decision:
    """Everything in a response that depends on risk rules."""
    reply_text: str
    risk_grade: str
    action: Optional[Action] = None
    follow_up: Optional[FollowUp] = None


def is_blocked_utterance(text: str) -> bool:
    """Rule check for controls that no confirmation can unlock."""
    return any(pattern.search(text) for pattern in _BLOCKED_PATTERNS)


def claims_completion(text: str) -> bool:
    return _COMPLETED.search(text) is not None


def blocked() -> Decision:
    return Decision(BLOCKED_REPLY, "BLOCKED")


def read(text: str) -> Decision:
    return Decision(text.strip()[:REPLY_TEXT_MAX_LENGTH], "READ")


def _follow_up(kind: str) -> FollowUp:
    return FollowUp(type=kind, expires_in_s=FOLLOW_UP_EXPIRES_IN_S)


def clarify(text: str) -> Decision:
    return Decision(text, "READ", follow_up=_follow_up("clarify"))


def decide(proposals: list[dict[str, Any]], risk_hint: Optional[str]) -> Decision:
    """
    Turn one or more proposed actions into a graded decision.

    The grade is the highest of the edge hint and the action's own minimum, so a
    hint can raise it but never lower it.
    """
    if risk_hint == "BLOCKED" or any(p["name"] not in SLOT_MODELS for p in proposals):
        return blocked()
    if len(proposals) > 1:
        return clarify(ONE_AT_A_TIME_REPLY)

    name = proposals[0]["name"]
    slots = {
        key: value.strip() if isinstance(value, str) else value
        for key, value in proposals[0]["slots"].items() if value is not None
    }
    try:
        action = Action(name=name, slots=slots)
    except ValidationError:
        return clarify(CLARIFY_REPLIES[name])

    if name in ALWAYS_CONFIRM or risk_hint == "CONFIRM_ACTION":
        return Decision(
            f"{_describe(action)}까요?", "CONFIRM_ACTION", action, _follow_up("confirm")
        )
    return Decision(f"{_describe(action)}게요.", "SAFE_ACTION", action)


def _describe(action: Action) -> str:
    """Phrase that becomes an announcement with "게요" and a question with "까요"."""
    slots = action.slots
    if action.name == "aircon_set":
        if slots.get("power") == "off":
            return "에어컨을 끌"
        return f"에어컨을 {slots['temp']}도로 맞출" if "temp" in slots else "에어컨을 켤"
    if action.name == "media_play":
        return {
            "play": "음악을 틀",
            "pause": "음악을 잠시 멈출",
            "next": "다음 곡으로 넘길",
            "previous": "이전 곡으로 돌아갈",
            "stop": "음악을 끌",
        }[slots["action"]]
    if action.name == "seat_heat":
        seat = "운전석" if slots["seat"] == "driver" else "조수석"
        return f"{seat} 열선을 {'켤' if slots['power'] == 'on' else '끌'}"
    if action.name == "radio_tune":
        if "freq" in slots:
            return f"라디오를 {slots['freq']:g} 메가헤르츠로 맞출"
        return f"라디오를 {slots['station']} 채널로 맞출"
    if action.name == "nav_destination":
        return f"{slots['dest']}{_direction_particle(slots['dest'])} 안내를 시작할"
    return f"통화 대상은 {slots['target']}, 전화를 걸"


def _direction_particle(word: str) -> str:
    """"으로" after a final consonant other than ㄹ, otherwise "로"."""
    code = ord(word[-1]) - ord("가")
    has_final = 0 <= code <= ord("힣") - ord("가") and code % 28 not in (0, 8)
    return "으로" if has_final else "로"


def parse_llm_output(text: str) -> tuple[str, list[dict[str, Any]]]:
    """
    Read the JSON the prompt asks for.

    Raises:
        ValueError: The output cannot be used: not the requested JSON, no answer
            and no action, or an answer claiming that a control was carried out.
    """
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("not an object")
    reply_text, proposals = data.get("reply_text"), data.get("actions")
    if not isinstance(proposals, list) or not all(
        isinstance(p, dict) and isinstance(p.get("name"), str) and isinstance(p.get("slots"), dict)
        for p in proposals
    ):
        raise ValueError("invalid actions")
    if not proposals and (
        not isinstance(reply_text, str) or not reply_text.strip() or claims_completion(reply_text)
    ):
        raise ValueError("unusable reply_text")
    return reply_text, proposals


# Reference rule for a pending CONFIRM_ACTION. The edge decides this locally and
# the cloud keeps no pending state, so no endpoint calls it. Do not use
# guards.should_clarify() here: it treats every one or two letter word as noise.
_AFFIRMATIVES = frozenset({"응", "네"})


def is_confirmed(answer: Optional[str], elapsed_s: float) -> bool:
    """
    True only for a short yes within the time limit. A no, silence (None), an
    unclear answer and an expired wait all cancel the action.
    """
    if answer is None or not 0 <= elapsed_s <= FOLLOW_UP_EXPIRES_IN_S:
        return False
    return answer.strip().rstrip(".!~ ") in _AFFIRMATIVES
