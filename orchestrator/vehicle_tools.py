"""
Mock vehicle tools and the single authorization check in front of them.

`authorize` is the second guardrail layer: /v1/edge/query uses it to grade what
an LLM or a stored intent proposes, /v1/tools/execute uses it before it runs a
tool. The handlers only change an in-memory mock state. Nothing here reaches a
vehicle, a phone or a network (docs/PHASE2_GUARDRAILS.md).
"""

import copy
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, Literal, Optional

from pydantic import ValidationError

from orchestrator.edge_contract import ALWAYS_CONFIRM, SLOT_MODELS, Action

MAX_SESSIONS = 64
SESSION_TTL_S = 30 * 60

State = dict[str, dict[str, Any]]


def _initial_state() -> State:
    return {
        "climate": {"power": "off", "temp": 22},
        "fan": {"level": "auto"},
        "defrost": {"front": "off", "rear": "off"},
        "seats": {"driver": "off", "passenger": "off"},
        "media": {"last_action": None},
        "radio": {"freq": None, "station": None},
        "nav": {"destination": None},
        "phone": {"last_target": None},
    }


# --- Handlers: change the given state in place ---------------------------------

def _aircon_set(state: State, slots: dict[str, Any]) -> None:
    state["climate"].update(slots)


def _media_play(state: State, slots: dict[str, Any]) -> None:
    state["media"]["last_action"] = slots["action"]


def _nav_destination(state: State, slots: dict[str, Any]) -> None:
    state["nav"]["destination"] = slots["dest"]


def _phone_call(state: State, slots: dict[str, Any]) -> None:
    state["phone"]["last_target"] = slots["target"]


def _seat_heat(state: State, slots: dict[str, Any]) -> None:
    state["seats"][slots["seat"]] = slots["power"]


def _radio_tune(state: State, slots: dict[str, Any]) -> None:
    state["radio"] = {"freq": None, "station": None, **slots}


def _fan_set(state: State, slots: dict[str, Any]) -> None:
    state["fan"]["level"] = slots["level"]


def _defrost_set(state: State, slots: dict[str, Any]) -> None:
    state["defrost"][slots["position"]] = slots["power"]


@dataclass(frozen=True)
class Tool:
    name: str
    kind: Literal["read", "write"]
    min_risk_grade: str
    idempotent: bool
    result_text: str  # fixed: never contains a slot value
    handler: Optional[Callable[[State, dict[str, Any]], None]] = None  # write tools only


def _write(name: str, handler: Callable, result_text: str) -> Tool:
    grade = "CONFIRM_ACTION" if name in ALWAYS_CONFIRM else "SAFE_ACTION"
    return Tool(name, "write", grade, True, result_text, handler)


TOOLS: dict[str, Tool] = {tool.name: tool for tool in (
    _write("aircon_set", _aircon_set, "모의 차량의 에어컨 설정을 바꿨어요."),
    _write("media_play", _media_play, "모의 차량의 음악 재생 상태를 바꿨어요."),
    _write("nav_destination", _nav_destination, "모의 차량의 목적지를 설정했어요."),
    _write("phone_call", _phone_call, "모의 통화 요청을 기록했어요. 실제로 전화를 걸지는 않아요."),
    _write("seat_heat", _seat_heat, "모의 차량의 열선 설정을 바꿨어요."),
    _write("radio_tune", _radio_tune, "모의 차량의 라디오 채널을 바꿨어요."),
    _write("fan_set", _fan_set, "모의 차량의 바람 세기를 바꿨어요."),
    _write("defrost_set", _defrost_set, "모의 차량의 성에 제거 설정을 바꿨어요."),
    Tool("vehicle_status", "read", "READ", True, "모의 차량의 현재 상태예요."),
    Tool("weather_now", "read", "READ", True,
         "모의 날씨 정보예요. 맑고 기온은 20도예요. 비 올 확률은 10퍼센트, 바람은 약해요."),
    Tool("schedule_now", "read", "READ", True,
         "모의 일정이에요. 오전 10시 팀 회의, 오후 3시 정비소 예약이 있어요."),
)}


# --- Authorization -------------------------------------------------------------

@dataclass(frozen=True)
class Authorization:
    outcome: Literal["allowed", "blocked", "invalid_slots", "needs_confirmation"]
    risk_grade: str
    reason_code: Optional[str] = None
    tool: Optional[Tool] = None       # None if the name is not in the registry
    slots: Optional[dict[str, Any]] = None  # validated; None if refused before validation


def authorize(
    name: str,
    slots: dict[str, Any],
    risk_hint: Optional[str] = None,
    confirmed: bool = False,
    allow_read: bool = False,
) -> Authorization:
    """
    Decide whether a tool may run.

    The hint can raise the grade of a write tool but never lower it. Read tools
    are only known where `allow_read` is set: the contract's `action` has no place
    for them, so an LLM proposing one is refused like any unknown name.
    """
    tool = TOOLS.get(name)
    if tool and tool.kind == "read" and not allow_read:
        tool = None
    if risk_hint == "BLOCKED":
        return Authorization("blocked", "BLOCKED", "blocked_hint", tool)
    if tool is None:
        return Authorization("blocked", "BLOCKED", "unknown_tool")

    if tool.kind == "read":
        if slots:
            return Authorization("invalid_slots", "READ", "slot_invalid", tool)
        return Authorization("allowed", "READ", None, tool, {})

    slots = {k: v.strip() if isinstance(v, str) else v for k, v in slots.items()}
    try:
        slots = Action(name=name, slots=slots).slots
    except ValidationError:
        return Authorization("invalid_slots", tool.min_risk_grade, "slot_invalid", tool)

    grade = "CONFIRM_ACTION" if risk_hint == "CONFIRM_ACTION" else tool.min_risk_grade
    if grade == "CONFIRM_ACTION" and not confirmed:
        return Authorization("needs_confirmation", grade, "confirmation_missing", tool, slots)
    return Authorization("allowed", grade, None, tool, slots)


# --- Mock state ----------------------------------------------------------------

class VehicleSessions:
    """Mock vehicle state per session, in memory only, bounded in number and age."""

    def __init__(self, clock: Callable[[], float]):
        self._clock = clock
        self._lock = threading.Lock()
        # session_id -> (last use, state), least recently used first
        self._sessions: OrderedDict[str, tuple[float, State]] = OrderedDict()

    def __len__(self) -> int:
        return len(self._sessions)

    def _purge(self) -> None:
        now = self._clock()
        while self._sessions:
            session_id, (last_use, _) = next(iter(self._sessions.items()))
            if now - last_use < SESSION_TTL_S:
                break
            del self._sessions[session_id]

    def snapshot(self, session_id: str) -> State:
        """A copy of the state. Reading neither creates nor extends a session."""
        with self._lock:
            self._purge()
            entry = self._sessions.get(session_id)
            return copy.deepcopy(entry[1]) if entry else _initial_state()

    def apply(self, session_id: str, tool: Tool, slots: dict[str, Any]) -> State:
        """Run a write tool and return a copy of the new state."""
        with self._lock:
            self._purge()
            entry = self._sessions.pop(session_id, None)
            state = entry[1] if entry else _initial_state()
            tool.handler(state, slots)
            self._sessions[session_id] = (self._clock(), state)
            if len(self._sessions) > MAX_SESSIONS:
                self._sessions.popitem(last=False)
            return copy.deepcopy(state)

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()


# The registry must offer exactly the contract's actions as write tools.
assert {t.name for t in TOOLS.values() if t.kind == "write"} == set(SLOT_MODELS)
