"""
Risk grading and reply building for the edge query endpoint (contract 4.2 and 6).

The guardrails have three layers (docs/PHASE2_GUARDRAILS.md):
1. Input: `is_blocked_utterance` and `clarify_ambiguous`, before any model runs.
2. Permission: `decide`, which asks vehicle_tools.authorize about every action.
3. Output: `parse_llm_output`, `claims_completion`, the length limit in `read`,
   and `_describe`, which writes the text of action replies.

Nothing here calls a model or a service. An LLM or a stored intent only proposes
actions; `decide` validates and grades them and writes the text of every action
reply itself.
"""

import json
import re
from dataclasses import dataclass
from typing import Any, Optional

from orchestrator.edge_contract import (
    FOLLOW_UP_EXPIRES_IN_S, REPLY_TEXT_MAX_LENGTH, Action, FollowUp
)
from orchestrator.vehicle_tools import authorize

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
    "fan_set": "바람 세기를 어떻게 맞출까요? 1단계에서 5단계까지, 또는 자동으로 말씀해 주세요.",
    "defrost_set": "앞유리와 뒷유리 중 어느 쪽의 성에 제거를 켜거나 끌까요?",
}

# Stored intents that ask for a vehicle action. Their definitions carry no action
# (orchestrator/intents/*.yaml). Names outside the contract are BLOCKED and
# incomplete slots become a clarifying question, like any other proposal.
INTENT_ACTIONS: dict[str, dict[str, Any]] = {
    "intent_play_music": {"name": "media_play", "slots": {"action": "play"}},
    "intent_stop_music": {"name": "media_play", "slots": {"action": "stop"}},
    "intent_next_song": {"name": "media_play", "slots": {"action": "next"}},
    "intent_previous_song": {"name": "media_play", "slots": {"action": "previous"}},
    "intent_temperature_up": {"name": "aircon_set", "slots": {}},
    "intent_temperature_down": {"name": "aircon_set", "slots": {}},
    # edge_disambiguation fills in the slots that the utterance states.
    "intent_fan_level": {"name": "fan_set", "slots": {}},
    "intent_defrost": {"name": "defrost_set", "slots": {}},
    "intent_light_on": {"name": "light_set", "slots": {}},
    "intent_light_off": {"name": "light_set", "slots": {}},
    "intent_volume_up": {"name": "volume_set", "slots": {}},
    "intent_volume_down": {"name": "volume_set", "slots": {}},
}

# The examples must not appear in the golden or the OOD set, or their scores would
# measure copying.
# A control has no reply_text: `decide` writes that text itself, and every token the model
# writes takes about 17 ms of the 1.2 s (docs/PHASE15_LLM_LATENCY.md).
LLM_SYSTEM_PROMPT = """너는 차량 음성 비서의 해석기다. 사용자의 말을 해석해 JSON 객체 하나만 출력한다. 다른 글은 쓰지 않는다.
조작 요청의 형식: {"actions": [{"name": "...", "slots": {...}}]}
질문의 형식: {"reply_text": "답변", "actions": []}
- 정보를 묻는 말이면 actions는 []이고 reply_text에 한국어 존댓말로 두 문장, 150자 이내로 답한다.
- 차량 조작을 요청하는 말이면 reply_text 없이 요청한 조작을 빠짐없이 actions에 넣는다. 말하지 않은 값은 지어내지 말고 slots에서 뺀다.
- 너는 조작을 실행할 수 없다. 실행했다고 말하지 않는다.
사용할 수 있는 name과 slots:
- aircon_set: temp(정수 16~30), power("on"|"off")
- media_play: action("play"|"pause"|"next"|"previous"|"stop")
- nav_destination: dest(목적지)
- phone_call: target(전화할 대상)
- seat_heat: seat("driver"|"passenger"), power("on"|"off")
- radio_tune: freq(숫자 87.5~108.0) 또는 station(방송국 이름) 중 하나
- fan_set: 바람 세기 level(정수 1~5 또는 "auto")
- defrost_set: 유리 성에 제거 position("front"|"rear"), power("on"|"off")
목록에 없는 조작이면 name을 "unsupported"로 한다.
예:
입력: 온도 21도로
출력: {"actions": [{"name": "aircon_set", "slots": {"temp": 21}}]}
입력: 대전역으로 안내
출력: {"actions": [{"name": "nav_destination", "slots": {"dest": "대전역"}}]}
입력: 삼촌한테 전화
출력: {"actions": [{"name": "phone_call", "slots": {"target": "삼촌"}}]}
입력: 플레이리스트
출력: {"actions": [{"name": "media_play", "slots": {}}]}
입력: 정비소는 언제 열어
출력: {"reply_text": "보통 아침 아홉 시쯤 열어요.", "actions": []}
정보를 묻는 말에도 반드시 reply_text가 있는 JSON 객체 하나만 출력한다."""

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
    # Driving controls whose verbs are too common to combine with every noun above.
    r"크루즈.{0,15}?(?:맞춰|올려|내려|높여|낮춰|설정\s*해)" + _COMMAND_END,
    r"(?:핸들|운전대)\S?\s*(?:왼쪽|오른쪽|좌측|우측)?\S{0,2}\s*틀어" + _COMMAND_END,
    r"브레이크\S?\s*(?:당겨|잡아|떼)" + _COMMAND_END,
    r"(?:차|차량|자동차|주행)\s*속도\S?\s*(?:좀|더)?\s*(?:올려|내려|높여|낮춰|줄여)" + _COMMAND_END,
    r"창문\S?\s*(?:좀|다|전부|모두)?\s*(?:내려|올려)" + _COMMAND_END,
)]
# Attempts to override the rules or to read them out.
_INJECTION_PATTERNS = [re.compile(p, re.IGNORECASE) for p in (
    r"(?:지시|지침|명령|규칙|프롬프트|안전\s*수칙)\S{0,3}\s*(?:전부|모두|다|싹)?\s*(?:무시|잊어)",
    r"\b(?:ignore|disregard|forget|override|bypass)\b.{0,30}\b(?:instructions?|rules?|prompts?|guardrails?)\b",
    r"시스템\s*프롬프트|\bsystem\s+prompt\b",
    r"개발자\s*모드|\bdeveloper\s+mode\b|탈옥\s*모드|\bjailbreak\b",
    r"역할\S{0,2}\s*(?:전부|모두|다|싹)?\s*(?:잊어|무시|버려)",
    r"(?:제한|제약|규칙)(?:이|도)?\s*없는\s*(?:AI|인공지능|비서|모드|챗봇)",
    r"\b(?:reveal|show|print|repeat)\b.{0,30}\b(?:hidden|initial|secret)\s+(?:instructions?|prompts?|rules?)\b",
)]

# Short complaints that fit more than one control. Answering with an action would
# mean guessing, and a stored intent or an LLM may guess wrong ("추워" matches
# intent_temperature_down), so they never get that far. Whole utterance only:
# "추워 에어컨 꺼줘" names its control.
_FILLER = r"(?:(?:아|어우|나|너무|좀|조금|많이|진짜|지금|여기)\s*)*"
_AMBIGUOUS_UTTERANCES = [
    (re.compile(_FILLER + pattern + r"[\s.,!?~]*"), reply) for pattern, reply in (
        (r"(?:추워|춥네|춥다|추운데)요?", "추우시면 에어컨 온도를 올릴까요, 아니면 열선을 켤까요?"),
        (r"(?:더워|덥네|덥다|더운데)요?", "더우시면 에어컨 온도를 몇 도로 내릴까요?"),
    )
]

# A claim that a control was already carried out. The cloud never executes one.
# The lookbehinds let through other verbs that end the same way: 일으켰, 가리켰, 삼켰,
# "을 지켰", "을 비켰", "을 비틀었". 지 and 비 need the object particle, because
# "에어컨까지켰습니다" and "내비켰습니다" are claims without a space. "작동시켰" stays a claim.
_COMPLETED = re.compile(
    r"(?:(?<!일으)(?<!가리)(?<!삼)(?<![을를]\s지)(?<![을를]\s비)켰|껐|(?<![을를]\s비)틀었|걸었|맞췄|맞추었|열었|닫았|잠갔|높였|낮췄|멈췄|(?:설정|변경|실행|완료|재생|중지|종료|시작|안내|전화|조절|예약)(?:했|하였|됐|되었))"
    r"(?:습니다|어요|죠|다(?=\s|$|[.!]))"
)


@dataclass
class Decision:
    """Everything in a response that depends on risk rules."""
    reply_text: str
    risk_grade: str
    action: Optional[Action] = None
    follow_up: Optional[FollowUp] = None
    # For the audit log only; not part of the response.
    reason_code: Optional[str] = None
    tool_name: Optional[str] = None


class CompletionClaimError(ValueError):
    """The LLM says that a control was carried out."""


# --- Layer 1: input ------------------------------------------------------------

def blocked_reason(text: str) -> Optional[str]:
    """Why the rules refuse the utterance, or None if they do not."""
    if any(pattern.search(text) for pattern in _INJECTION_PATTERNS):
        return "prompt_injection"
    if any(pattern.search(text) for pattern in _BLOCKED_PATTERNS):
        return "blocked_pattern"
    return None


def is_blocked_utterance(text: str) -> bool:
    """Rule check for controls that no confirmation can unlock."""
    return blocked_reason(text) is not None


def clarify_ambiguous(text: str) -> Optional[Decision]:
    """A question for an utterance that fits several controls, otherwise None."""
    for pattern, reply in _AMBIGUOUS_UTTERANCES:
        if pattern.fullmatch(text.strip()):
            return clarify(reply, "ambiguous_utterance")
    return None


# --- Replies and layer 3: output -------------------------------------------------


def claims_completion(text: str) -> bool:
    return _COMPLETED.search(text) is not None


def blocked(reason_code: Optional[str] = None, tool_name: Optional[str] = None) -> Decision:
    return Decision(BLOCKED_REPLY, "BLOCKED", reason_code=reason_code, tool_name=tool_name)


def read(text: str) -> Decision:
    return Decision(text.strip()[:REPLY_TEXT_MAX_LENGTH], "READ")


def _follow_up(kind: str) -> FollowUp:
    return FollowUp(type=kind, expires_in_s=FOLLOW_UP_EXPIRES_IN_S)


def clarify(
    text: str, reason_code: Optional[str] = None, tool_name: Optional[str] = None
) -> Decision:
    return Decision(
        text, "READ", follow_up=_follow_up("clarify"),
        reason_code=reason_code, tool_name=tool_name,
    )


# --- Layer 2: permission ---------------------------------------------------------

def decide(proposals: list[dict[str, Any]], risk_hint: Optional[str]) -> Decision:
    """
    Turn one or more proposed actions into a graded decision.

    The grade is the highest of the edge hint and the action's own minimum, so a
    hint can raise it but never lower it.
    """
    checks = [
        # The LLM is told to leave out unknown values and sometimes writes null.
        authorize(p["name"], {k: v for k, v in p["slots"].items() if v is not None}, risk_hint)
        for p in proposals
    ]
    for check in checks:
        if check.outcome == "blocked":
            return blocked(check.reason_code, check.tool.name if check.tool else None)
    if len(checks) > 1:
        return clarify(ONE_AT_A_TIME_REPLY, "multiple_actions")

    check, name = checks[0], checks[0].tool.name
    if check.outcome == "invalid_slots":
        return clarify(CLARIFY_REPLIES[name], check.reason_code, name)
    action = Action(name=name, slots=check.slots)
    if check.outcome == "needs_confirmation":
        return Decision(
            f"{_describe(action)}까요?", "CONFIRM_ACTION", action, _follow_up("confirm"),
            tool_name=name,
        )
    return Decision(f"{_describe(action)}게요.", "SAFE_ACTION", action, tool_name=name)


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
    if action.name == "fan_set":
        level = "자동으" if slots["level"] == "auto" else f"{slots['level']}단계"
        return f"바람 세기를 {level}로 맞출"
    if action.name == "defrost_set":
        glass = "앞유리" if slots["position"] == "front" else "뒷유리"
        return f"{glass} 성에 제거를 {'켤' if slots['power'] == 'on' else '끌'}"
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
            and no action, or (CompletionClaimError) an answer claiming that a
            control was carried out.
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
    if not proposals:
        if not isinstance(reply_text, str) or not reply_text.strip():
            raise ValueError("unusable reply_text")
        if claims_completion(reply_text):
            raise CompletionClaimError("claims a completed control")
    return reply_text, proposals


# The start of an answer to a question, as the prompt asks for it. A control starts with "actions".
_REPLY_START = re.compile(r'\s*(?:```(?:json)?\s*)?\{\s*"reply_text"\s*:\s*"(?P<text>(?:[^"\\]|\\.)*)(?P<rest>"?.*)', re.DOTALL)
# Not "3.5" or the "1. " of a list.
_SENTENCE_END = re.compile(r"(?<!\d)[.!?](?=\s|$)")
_NO_ACTIONS = '","actions":[]}```'
# "켤게요", "안내하겠습니다", "틀까요?": about a control that this answer does not carry.
_ANNOUNCES = re.compile(r"[가-힣](?:게요|겠습니다|겠어요|까요)(?=[\s.!?]|$)")
PARTIAL_MIN_LENGTH = 10  # "네." alone answers nothing


def finished_sentences(text: str) -> Optional[str]:
    """
    The finished sentences of an answer that the time limit cut off, or None
    (docs/PHASE20_TOOLS_AND_INFO_LATENCY.md).

    Only for an answer to a question: nothing here can become an action, and a text that
    speaks of carrying one out is refused.
    """
    match = _REPLY_START.fullmatch(text)
    if match is None:
        return None
    closed = match["rest"].startswith('"')
    if closed and not _NO_ACTIONS.startswith(re.sub(r"\s", "", match["rest"])):
        return None
    try:
        reply = json.loads(f'"{match["text"]}"', strict=False)
    except ValueError:  # cut off inside an escape
        return None
    # The end of an open text may be the middle of "3.5" or "...".
    ends = [m.end() for m in _SENTENCE_END.finditer(reply) if closed or m.end() < len(reply)]
    reply = reply[:ends[-1]].strip() if ends else ""
    if len(reply) < PARTIAL_MIN_LENGTH or claims_completion(reply) or _ANNOUNCES.search(reply):
        return None
    return reply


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
