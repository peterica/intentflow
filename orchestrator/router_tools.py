"""
Mock Tool Router - POST /v1/tools/execute (docs/PHASE2_GUARDRAILS.md)

Runs a tool against an in-memory mock vehicle, for learning and tests. It is not
part of the edge contract: in the real system the edge executes, not the cloud.
"""

import time
from typing import Any, Literal, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from orchestrator.edge_contract import REPLY_TEXT_MAX_LENGTH, SCHEMA_VERSION, RiskGrade, Uuid4
from orchestrator.idempotency import (
    IdempotencyConflict, IdempotencyStore, fingerprint, is_valid_key
)
from orchestrator.log_system import audit_event, get_logger, start_span
from orchestrator.log_system.trace_context import Span
from orchestrator.monitoring import edge_metrics
from orchestrator.router_edge import EdgeError, _authenticate, _require_json
from orchestrator.vehicle_tools import VehicleSessions, authorize

logger = get_logger(__name__)

router = APIRouter()

_clock = time.monotonic

# Looked up at call time so that a test can replace the clock.
sessions = VehicleSessions(clock=lambda: _clock())
idempotency = IdempotencyStore(clock=lambda: _clock())

# HTTP status and fixed message per error code. Kept apart from the contract's
# ERRORS, whose codes are fixed by docs/EDGE_CLOUD_CONTRACT.md.
ERRORS: dict[str, tuple[int, str]] = {
    "INVALID_REQUEST": (400, "invalid request"),
    "UNAUTHORIZED": (401, "unauthorized"),
    "BLOCKED": (403, "tool not allowed"),
    "CONFIRMATION_REQUIRED": (409, "confirmation required"),
    "IDEMPOTENCY_CONFLICT": (409, "idempotency key already used for another action"),
    "INTERNAL": (500, "internal error"),
}


class _ToolModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class ToolAction(_ToolModel):
    """Any name is accepted here: an unknown one is refused with BLOCKED, not as bad syntax."""
    name: str = Field(min_length=1, max_length=64)
    slots: dict[str, Any]


class ToolExecuteRequest(_ToolModel):
    schema_version: Literal["1.0"]
    request_id: Uuid4
    session_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")
    action: ToolAction
    risk_hint: Optional[RiskGrade] = None
    confirmed: bool = False


class ToolExecuteResponse(_ToolModel):
    schema_version: Literal["1.0"]
    trace_id: Uuid4
    request_id: Uuid4
    applied: bool   # this request changed the mock state
    replayed: bool  # stored result of an earlier request with the same key
    risk_grade: RiskGrade
    action: ToolAction
    follow_up: None = None
    state: dict[str, dict[str, Any]]
    result_text: str = Field(min_length=1, max_length=REPLY_TEXT_MAX_LENGTH)


class ToolErrorDetail(_ToolModel):
    code: Literal[
        "INVALID_REQUEST", "UNAUTHORIZED", "BLOCKED",
        "CONFIRMATION_REQUIRED", "IDEMPOTENCY_CONFLICT", "INTERNAL"
    ]
    message: str


class ToolExecuteError(_ToolModel):
    schema_version: Literal["1.0"]
    trace_id: Uuid4
    error: ToolErrorDetail


async def _execute(request: Request, root: Span) -> ToolExecuteResponse:
    _authenticate(request)
    try:
        _require_json(request)
        body = ToolExecuteRequest.model_validate_json(await request.body())
    except (EdgeError, ValidationError):
        audit_event("tool_rejected", outcome="rejected", source="tools",
                    reason_code="invalid_request")
        raise EdgeError("INVALID_REQUEST") from None

    check = authorize(
        body.action.name, body.action.slots, body.risk_hint, body.confirmed, allow_read=True
    )
    tool = check.tool
    root.set_attributes(
        session_id=body.session_id,
        tool_name=tool.name if tool else None,
        risk_grade=check.risk_grade,
    )

    def audit(event: str, outcome: str, reason_code: Optional[str] = None) -> None:
        audit_event(
            event, outcome=outcome, source="tools", session_id=body.session_id,
            risk_grade=check.risk_grade, tool_name=tool.name if tool else None,
            reason_code=reason_code, slot_names=sorted(check.slots or {}),
        )

    if check.outcome == "blocked":
        audit("guardrail_blocked", "blocked", check.reason_code)
        edge_metrics.count_blocked(check.reason_code)
        raise EdgeError("BLOCKED")
    if check.outcome == "invalid_slots":
        audit("tool_rejected", "rejected", check.reason_code)
        raise EdgeError("INVALID_REQUEST")
    if check.outcome == "needs_confirmation":
        audit("confirmation_required", "rejected", check.reason_code)
        raise EdgeError("CONFIRMATION_REQUIRED")

    if tool.kind == "read":
        state, applied, replayed = sessions.snapshot(body.session_id), False, False
    else:
        key = request.headers.get("Idempotency-Key")
        if not is_valid_key(key):
            audit("tool_rejected", "rejected", "idempotency_key_invalid")
            raise EdgeError("INVALID_REQUEST")
        try:
            state, replayed = idempotency.run(
                body.session_id, key, fingerprint(tool.name, check.slots),
                lambda: sessions.apply(body.session_id, tool, check.slots),
            )
        except IdempotencyConflict:
            audit("idempotency_conflict", "rejected", "idempotency_key_reused")
            raise EdgeError("IDEMPOTENCY_CONFLICT") from None
        applied = not replayed
        audit(*(("tool_replayed", "replayed") if replayed else ("tool_applied", "applied")))

    root.set_attributes(
        outcome="applied" if applied else "replayed" if replayed else "read", replayed=replayed
    )
    return ToolExecuteResponse(
        schema_version=SCHEMA_VERSION,
        trace_id=request.state.trace_id,
        request_id=body.request_id,
        applied=applied,
        replayed=replayed,
        risk_grade=check.risk_grade,
        action=ToolAction(name=tool.name, slots=check.slots),
        state=state,
        result_text=tool.result_text,
    )


def _error_response(code: str, trace_id: str) -> JSONResponse:
    status, message = ERRORS[code]
    body = ToolExecuteError(
        schema_version=SCHEMA_VERSION,
        trace_id=trace_id,
        error=ToolErrorDetail(code=code, message=message),
    )
    return JSONResponse(
        body.model_dump(mode="json"),
        status_code=status,
        headers={"WWW-Authenticate": "Bearer"} if status == 401 else None,
    )


@router.post(
    "/execute",
    response_model=ToolExecuteResponse,
    responses={
        status: {
            "model": ToolExecuteError,
            "description": ", ".join(c for c, (s, _) in ERRORS.items() if s == status),
        }
        for status, _ in ERRORS.values()
    },
    openapi_extra={
        "parameters": [{
            "name": "Idempotency-Key", "in": "header", "required": False,
            "description": "Required for write tools.",
            "schema": {"type": "string", "pattern": "^[A-Za-z0-9._:-]{8,128}$"},
        }],
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": ToolExecuteRequest.model_json_schema(
                ref_template="#/components/schemas/{model}"
            )}},
        },
    },
)
async def execute_tool(request: Request):
    """Run a mock vehicle tool. Authentication comes before body parsing."""
    with start_span("tool.execute", {"tool_name": None, "replayed": False}) as root:
        try:
            response = await _execute(request, root)
            result, code = JSONResponse(response.model_dump(mode="json")), None
        except EdgeError as e:
            code = e.code
        except Exception as e:
            # The type only: exception text can contain slot values.
            logger.error("Tool execution failed", extra={"error_type": type(e).__name__})
            code = "INTERNAL"
        if code:
            root.set_attributes(
                outcome="blocked" if code == "BLOCKED" else "rejected", error_code=code
            )
            logger.warning("Tool execution rejected", extra={"error_code": code})
            result = _error_response(code, request.state.trace_id)
    edge_metrics.count_tool(root.attributes["tool_name"], root.attributes["outcome"])
    return result
