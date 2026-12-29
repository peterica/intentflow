"""
Edge-Cloud contract models (docs/EDGE_CLOUD_CONTRACT.md, schema_version 1.0).

The JSON Schemas in that document are the source of truth. These models enforce
the same rules at runtime; tests/test_edge_query.py compares the two.
"""

from enum import Enum
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from orchestrator.log_system.trace_context import UUID4_PATTERN

SCHEMA_VERSION = "1.0"

# How long the edge may wait for the driver's answer (`follow_up.expires_in_s`).
FOLLOW_UP_EXPIRES_IN_S = 10

REPLY_TEXT_MAX_LENGTH = 200


def _integral_float_to_int(value: Any) -> Any:
    """JSON Schema counts 22.0 as an integer; strict pydantic does not."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


Integer = Annotated[int, BeforeValidator(_integral_float_to_int)]
Uuid4 = Annotated[str, Field(pattern=f"^{UUID4_PATTERN}$")]
Power = Literal["on", "off"]
RiskGrade = Literal["READ", "SAFE_ACTION", "CONFIRM_ACTION", "BLOCKED"]
ErrorCode = Literal[
    "INVALID_REQUEST", "UNAUTHORIZED", "RATE_LIMITED",
    "INTERNAL", "UNAVAILABLE", "DEADLINE_EXCEEDED"
]


class _ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class EdgeQueryRequest(_ContractModel):
    schema_version: Literal["1.0"]
    request_id: Uuid4
    session_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")
    utterance: str = Field(min_length=1, max_length=200, pattern=r"\S")
    escalation_reason: Literal["unknown", "low_confidence", "complex"]
    edge_intent: Literal[
        "aircon_set", "media_play", "nav_destination", "phone_call",
        "seat_heat", "radio_tune", "unknown"
    ]
    # Edge cosine. Not comparable with the certainty score of the vector search.
    edge_confidence: float = Field(ge=-1.0, le=1.0)
    network_state: Literal["ONLINE", "DEGRADED"]
    deadline_ms: Integer = Field(ge=200, le=2000)
    risk_hint: Optional[RiskGrade] = None

    @model_validator(mode="after")
    def _reason_matches_intent(self):
        if self.escalation_reason == "unknown" and self.edge_intent != "unknown":
            raise ValueError("reason unknown requires edge_intent unknown")
        if self.escalation_reason == "low_confidence" and self.edge_intent == "unknown":
            raise ValueError("reason low_confidence requires a known edge_intent")
        return self


class _AirconSlots(_ContractModel):
    temp: Integer = Field(default=None, ge=16, le=30)
    power: Power = None

    @model_validator(mode="after")
    def _not_empty(self):
        if not self.model_fields_set:
            raise ValueError("temp or power required")
        return self


class _MediaSlots(_ContractModel):
    action: Literal["play", "pause", "next", "previous", "stop"]


class _NavSlots(_ContractModel):
    dest: str = Field(min_length=1, max_length=100, pattern=r"\S")


class _PhoneSlots(_ContractModel):
    target: str = Field(min_length=1, max_length=50, pattern=r"\S")


class _SeatHeatSlots(_ContractModel):
    seat: Literal["driver", "passenger"]
    power: Power


class _RadioSlots(_ContractModel):
    freq: float = Field(default=None, ge=87.5, le=108.0)
    station: str = Field(default=None, min_length=1, max_length=50)

    @model_validator(mode="after")
    def _exactly_one(self):
        if len(self.model_fields_set) != 1:
            raise ValueError("exactly one of freq and station required")
        return self


class _FanSlots(_ContractModel):
    level: Union[Literal["auto"], Annotated[Integer, Field(ge=1, le=5)]]


class _DefrostSlots(_ContractModel):
    position: Literal["front", "rear"]
    power: Power


# The only actions the edge can execute.
SLOT_MODELS: dict[str, type[_ContractModel]] = {
    "aircon_set": _AirconSlots,
    "media_play": _MediaSlots,
    "nav_destination": _NavSlots,
    "phone_call": _PhoneSlots,
    "seat_heat": _SeatHeatSlots,
    "radio_tune": _RadioSlots,
    "fan_set": _FanSlots,
    "defrost_set": _DefrostSlots,
}

# These reach other people or change the route: never executed unconfirmed.
ALWAYS_CONFIRM = frozenset({"nav_destination", "phone_call"})


class Action(_ContractModel):
    name: str
    slots: dict[str, Any]

    @model_validator(mode="after")
    def _slots_match_name(self):
        if self.name not in SLOT_MODELS:
            raise ValueError("unknown action")
        slots = SLOT_MODELS[self.name].model_validate(self.slots)
        self.slots = slots.model_dump(exclude_unset=True)
        return self


class FollowUp(_ContractModel):
    type: Literal["confirm", "clarify"]
    expires_in_s: Integer = Field(ge=1, le=30)


class ReplySource(str, Enum):
    """The first three equal fallback_handler.FallbackSource."""
    INTENT = "intent"
    LLM = "llm"
    DEFAULT = "default"
    GUARD = "guard"


class EdgeQueryResponse(_ContractModel):
    schema_version: Literal["1.0"]
    trace_id: Uuid4
    request_id: Uuid4
    reply_text: str = Field(min_length=1, max_length=REPLY_TEXT_MAX_LENGTH, pattern=r"\S")
    intent_id: Optional[Annotated[str, Field(min_length=1, max_length=64)]]
    action: Optional[Action]
    risk_grade: RiskGrade
    needs_confirmation: bool
    follow_up: Optional[FollowUp]
    source: ReplySource
    degraded: bool
    latency_ms: Integer = Field(ge=0)

    @model_validator(mode="after")
    def _grade_rules(self):
        follow_up = self.follow_up.type if self.follow_up else None
        has_action = self.action is not None
        allowed_follow_ups = {
            "READ": (None, "clarify"),
            "SAFE_ACTION": (None,),
            "CONFIRM_ACTION": ("confirm",),
            "BLOCKED": (None,),
        }[self.risk_grade]
        if has_action != (self.risk_grade in ("SAFE_ACTION", "CONFIRM_ACTION")):
            raise ValueError("action does not fit the risk grade")
        if self.needs_confirmation != (self.risk_grade == "CONFIRM_ACTION"):
            raise ValueError("needs_confirmation does not fit the risk grade")
        if follow_up not in allowed_follow_ups:
            raise ValueError("follow_up does not fit the risk grade")
        if self.risk_grade == "SAFE_ACTION" and self.action.name in ALWAYS_CONFIRM:
            raise ValueError("action requires confirmation")
        return self


class ErrorDetail(_ContractModel):
    code: ErrorCode
    message: str = Field(min_length=1, max_length=200)


class EdgeQueryError(_ContractModel):
    schema_version: Literal["1.0"]
    trace_id: Uuid4
    error: ErrorDetail


# HTTP status and fixed message per error code. Never put exception text or the
# utterance into a message.
ERRORS: dict[str, tuple[int, str]] = {
    "INVALID_REQUEST": (400, "invalid request"),
    "UNAUTHORIZED": (401, "unauthorized"),
    "RATE_LIMITED": (429, "rate limited"),
    "INTERNAL": (500, "internal error"),
    "UNAVAILABLE": (503, "service unavailable"),
    "DEADLINE_EXCEEDED": (504, "deadline exceeded"),
}
