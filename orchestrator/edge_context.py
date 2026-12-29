"""
Short conversation context per `session_id` and the follow-ups it explains
(docs/PHASE19_MULTITURN.md).

The context holds the last action of a session in memory for a short time: its name,
slots, grade and intent. It never holds an utterance or a reply, and nothing here
logs a value.

`resolve` only reads whole utterances with fixed wordings ("조금 더 낮춰줘"). Like an LLM
it merely proposes: edge_policy.decide validates and grades every proposal, so navigation
and calls are confirmed each time. Anything else is interpreted as if there were no context.
"""

import os
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Optional

from orchestrator import edge_policy

TTL_ENV = "EDGE_SESSION_TTL_S"
DEFAULT_TTL_S = 60.0
MAX_SESSIONS = 1024

TEMP_STEP = 2
TEMP_MIN, TEMP_MAX = 16, 30  # edge_contract._AirconSlots

CANCELLED_REPLY = "확인하지 않으신 요청은 실행하지 않아요. 이미 시작된 동작은 직접 멈춰 주세요."


def session_ttl_s() -> float:
    """
    Seconds after the last action until the context is forgotten; 0 switches it off.

    Raises:
        ValueError: Not a number, negative or infinite.
    """
    ttl = float(os.getenv(TTL_ENV, "").strip() or DEFAULT_TTL_S)
    if not 0 <= ttl < float("inf"):
        raise ValueError(f"{TTL_ENV} must be 0 or a positive number")
    return ttl


# --- Context -------------------------------------------------------------------

@dataclass(frozen=True)
class Context:
    """What the last answer with an action proposed. The edge does not report back."""
    name: str
    slots: dict[str, Any] = field(repr=False)  # may name a place or a person
    # SAFE_ACTION: the edge runs it at once. CONFIRM_ACTION: nobody here knows if it ran.
    risk_grade: str
    intent_id: Optional[str] = None
    # Values announced before this action, by action name; what an undo goes back to.
    before: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)
    # Something else was said since. "조금 더 낮춰줘" may then be about that.
    interrupted: bool = False

    def known(self) -> dict[str, dict[str, Any]]:
        """The values that hold after this action, as far as the cloud can tell."""
        values = dict(self.before)
        if self.risk_grade != "SAFE_ACTION":
            values.pop(self.name, None)
        elif self.name in ("radio_tune", "fan_set"):
            values[self.name] = self.slots
        elif self.name == "aircon_set" and "temp" in self.slots:
            values[self.name] = {"temp": self.slots["temp"]}
        return values


@dataclass(frozen=True)
class Resolved:
    kind: str  # "skip", "adjust", "undo", "again" or "cancel"
    decision: edge_policy.Decision


def advance(
    context: Optional[Context], decision: Optional[edge_policy.Decision],
    intent_id: Optional[str] = None, kind: Optional[str] = None,
) -> Optional[Context]:
    """The context after a turn. `decision` is None if the request ended in an error."""
    if decision and decision.action:
        return Context(
            decision.action.name, dict(decision.action.slots), decision.risk_grade, intent_id,
            before=context.known() if context else {},
        )
    if context is None or kind == "cancel":
        return None
    if decision and decision.reason_code == "ambiguous_utterance":
        return context  # "더워" does not change the subject
    return replace(context, interrupted=True)


class ContextStore:
    """Contexts in memory only, bounded in number and age like vehicle_tools.VehicleSessions."""

    def __init__(self, clock: Callable[[], float]):
        self._clock = clock
        self._lock = threading.Lock()
        # session_id -> (time of the last action, context), oldest first
        self._sessions: OrderedDict[str, tuple[float, Context]] = OrderedDict()

    def __len__(self) -> int:
        return len(self._sessions)

    def _purge(self) -> None:
        now, ttl = self._clock(), session_ttl_s()
        while self._sessions:
            session_id, (written_at, _) = next(iter(self._sessions.items()))
            if now - written_at < ttl:
                break
            del self._sessions[session_id]

    def get(self, session_id: str) -> Optional[Context]:
        """Reading does not extend a context."""
        with self._lock:
            self._purge()
            entry = self._sessions.get(session_id)
            return entry[1] if entry else None

    def update(
        self, session_id: str, change: Callable[[Optional[Context]], Optional[Context]]
    ) -> None:
        """
        Replace the context by `change(context)`, or forget it if that is None.

        Only a new action restarts the time to live, not a mark on the old one.
        """
        with self._lock:
            self._purge()
            written_at, old = self._sessions.get(session_id, (None, None))
            new = change(old)
            if new is None:
                self._sessions.pop(session_id, None)
            elif old is not None and (new is old or new.interrupted):
                self._sessions[session_id] = (written_at, new)
            elif session_ttl_s() > 0:
                self._sessions[session_id] = (self._clock(), new)
                self._sessions.move_to_end(session_id)
                if len(self._sessions) > MAX_SESSIONS:
                    self._sessions.popitem(last=False)

    def forget(self, session_id: str) -> None:
        self.update(session_id, lambda context: None)

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()


# --- Follow-ups ----------------------------------------------------------------

# Whole utterances only. A word that is not listed ("볼륨 조금 더 낮춰줘", "낮추지 마")
# leaves the utterance to the usual interpretation.
_LEAD = r"(?:(?:아|어|음|그럼|그러면|이제)[\s,]+)*"
_PLEASE = r"(?:\s?(?:줘|줘요|주세요|줄래|줄래요|봐|봐요))?"


def _whole(pattern: str) -> re.Pattern:
    return re.compile(rf"\s*{_LEAD}(?:{pattern})[\s.,!?~]*")


_TRACK = (
    r"\s?(?:곡|노래|음악|거|것|걸|트랙)?(?:으?로)?"
    rf"(?:\s?(?:좀\s?)?(?:틀어|들려|넘겨|넘어가|돌아가|가|재생\s?해){_PLEASE})?"
)
_SKIPS = {
    "next": _whole(rf"다음{_TRACK}"),
    "previous": _whole(rf"이전{_TRACK}"),
}

# "낮춰줘" and "좀 내려줘" alone name neither a control nor a direction from here: the
# driver may want to get out.
_MORE = r"(?:(?:조금|살짝|약간)(?:만)?(?:\s?더)?|더(?:\s?(?:조금|살짝|약간)(?:만)?)?)"
_AIRCON = r"(?:에어\s?[컨콘](?:\s?온도)?|(?:실내\s?)?온도)(?:를|을)?"
_BY = rf"(?:{_AIRCON}\s?(?:좀\s?)?(?:{_MORE}\s?)?|{_MORE}\s?(?:{_AIRCON}\s?)?)"
_ADJUSTMENTS = {
    -TEMP_STEP: _whole(rf"{_BY}(?:낮춰|내려|(?:시원하|차갑)게(?:\s?해)?){_PLEASE}"),
    +TEMP_STEP: _whole(rf"{_BY}(?:높여|올려|(?:따뜻|따듯)하게(?:\s?해)?){_PLEASE}"),
}

_UNDO = _whole(
    r"(?:(?:아까|방금)\s?)?(?:(?:한\s?)?(?:그거|그것|그건|거|것|건)\s?)?(?:좀\s?|다시\s?)?"
    rf"(?:취소(?:\s?(?:해|할래|할게|하자))?|되돌려|원래대로\s?(?:해|돌려|돌려놔)){_PLEASE}"
)

# The same place or person again. Both are confirmed by the driver every time.
_AGAIN = {
    "nav_destination": _whole(
        r"(?:아까\s?)?(?:거기|그곳)(?:로|까지)?\s?(?:다시\s?)?"
        rf"(?:(?:길\s?)?안내(?:\s?해)?|가|가자){_PLEASE}"
    ),
    "phone_call": _whole(
        r"(?:아까\s?)?(?:(?:거기|그\s?사람)(?:로|에|한테|에게)?\s?(?:다시\s?)?|다시\s?(?:한\s?번\s?)?)"
        rf"(?:전화|통화)(?:를)?\s?(?:좀\s?)?(?:해|걸어){_PLEASE}"
    ),
}

_OPPOSITE = {
    "play": "stop", "stop": "play", "pause": "play", "next": "previous", "previous": "next",
    "on": "off", "off": "on",
}


def _undo_slots(context: Context) -> Optional[dict[str, Any]]:
    """Slots that take the action back, or None if the earlier value is not known."""
    slots = context.slots
    if context.name == "media_play":
        return {"action": _OPPOSITE[slots["action"]]}
    if context.name in ("seat_heat", "defrost_set") or context.name == "aircon_set" and "temp" not in slots:
        return {**slots, "power": _OPPOSITE[slots["power"]]}
    return context.before.get(context.name)


def resolve(
    context: Optional[Context], utterance: str, risk_hint: Optional[str]
) -> Optional[Resolved]:
    """The answer to a follow-up, or None if the utterance has to be read on its own."""
    if context is None:
        return None
    name, slots = context.name, context.slots

    def propose(kind: str, new_slots: dict[str, Any], hint: Optional[str] = risk_hint) -> Resolved:
        return Resolved(kind, edge_policy.decide([{"name": name, "slots": new_slots}], hint))

    if _UNDO.fullmatch(utterance):
        if context.risk_grade == "CONFIRM_ACTION":
            # The edge asks for the confirmation and drops the action by itself. This answer
            # has no action, so it cannot start what is still waiting for a yes.
            return Resolved("cancel", edge_policy.read(CANCELLED_REPLY))
        undo = _undo_slots(context)
        if undo is None:
            return Resolved("undo", edge_policy.clarify(
                edge_policy.CLARIFY_REPLIES[name], "context_value_unknown", name))
        # The cloud does not see the vehicle, so the driver confirms what "back" means.
        return propose("undo", undo, "CONFIRM_ACTION")

    again = _AGAIN.get(name)
    if again and again.fullmatch(utterance):
        return propose("again", slots)

    # From here on the action may run without a confirmation.
    if context.interrupted or context.risk_grade != "SAFE_ACTION":
        return None
    if name == "media_play" and slots["action"] != "stop":
        for action, pattern in _SKIPS.items():
            if pattern.fullmatch(utterance):
                return propose("skip", {"action": action})
    if name == "aircon_set" and "temp" in slots and slots.get("power") != "off":
        for step, pattern in _ADJUSTMENTS.items():
            if pattern.fullmatch(utterance):
                temp = min(max(slots["temp"] + step, TEMP_MIN), TEMP_MAX)
                if temp == slots["temp"]:  # the question names the range
                    return Resolved("adjust", edge_policy.clarify(
                        edge_policy.CLARIFY_REPLIES[name], "context_temp_limit", name))
                return propose("adjust", {"temp": temp})
    return None
