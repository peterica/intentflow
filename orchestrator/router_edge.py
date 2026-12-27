"""
Edge Query Router - POST /v1/edge/query (docs/EDGE_CLOUD_CONTRACT.md)

Safety rules -> embedding -> vector search -> LLM -> graded, validated response,
all within the deadline the edge sends. The cloud only interprets the utterance;
the edge executes.
"""

import asyncio
import contextvars
import functools
import hashlib
import hmac
import os
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from orchestrator import edge_policy, template_renderer
from orchestrator.config import get_config
from orchestrator.edge_contract import (
    ERRORS, SCHEMA_VERSION, EdgeQueryError, EdgeQueryRequest, EdgeQueryResponse, ErrorDetail,
    ReplySource
)
from orchestrator.log_system import audit_event, get_logger
from orchestrator.router_voice import embed, fallback_handler, vdb
from orchestrator.svc_llm import LLMService

logger = get_logger(__name__)

router = APIRouter()

API_KEYS_ENV = "EDGE_API_KEYS"

# Time budget in seconds (contract 7.2). These are targets: cloud latency has not
# been measured yet.
MAX_DEADLINE_S = 2.0
RETRIEVAL_S = 0.150 + 0.150  # embedding + vector search
LLM_LIMIT_S = {"ONLINE": 1.200, "DEGRADED": 0.400}
RESPONSE_RESERVE_S = 0.100
LLM_MIN_S = 0.200

# Blocking calls run here so that an abandoned one cannot hold up the event loop
# or the default executor.
_executor = ThreadPoolExecutor(max_workers=16, thread_name_prefix="edge-query")

_clock = time.monotonic


class EdgeError(Exception):
    """Ends the request with the standard error body for `code`."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _api_keys() -> list[str]:
    """Per-device keys, comma separated. Remove one to revoke that device."""
    return [key.strip() for key in os.getenv(API_KEYS_ENV, "").split(",") if key.strip()]


def warn_if_no_api_keys() -> None:
    if not _api_keys():
        logger.warning(f"{API_KEYS_ENV} is not set; /v1/edge/query rejects every request")


def _authenticate(request: Request) -> None:
    """Check the Bearer token against every key. No configured key means no access."""
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    # Digests have equal length, so the comparison does not reveal a key's length.
    token_digest = hashlib.sha256(token.strip().encode()).digest()
    matched = False
    for key in _api_keys():
        matched |= hmac.compare_digest(token_digest, hashlib.sha256(key.encode()).digest())
    if scheme.lower() != "bearer" or not matched:
        raise EdgeError("UNAUTHORIZED")


def _require_json(request: Request) -> None:
    content_type = request.headers.get("Content-Type", "").partition(";")[0]
    if content_type.strip().lower() != "application/json":
        raise EdgeError("INVALID_REQUEST")


async def _parse(request: Request) -> EdgeQueryRequest:
    _require_json(request)
    try:
        # The body carries the deadline, so only the maximum is known until it is read.
        body = await asyncio.wait_for(
            request.body(), request.state.received_at + MAX_DEADLINE_S - _clock()
        )
    except asyncio.TimeoutError:
        raise EdgeError("DEADLINE_EXCEEDED") from None
    try:
        return EdgeQueryRequest.model_validate_json(body)
    except ValidationError:
        raise EdgeError("INVALID_REQUEST") from None


@functools.lru_cache(maxsize=1)
def _ollama() -> LLMService:
    return LLMService(provider="ollama")


def _llm_service() -> Optional[LLMService]:
    """The configured LLM, or None if FALLBACK_ENABLED=false."""
    llm = fallback_handler.llm_service
    if llm is not None and llm.provider == "claude-cli":
        # Measured at 1.7-4.0 s with this prompt, so it cannot meet LLM_LIMIT_S.
        return _ollama()
    return llm


async def _call(function: Callable[[], Any], timeout: float) -> Any:
    """Run a blocking call in a worker thread; a result after `timeout` is dropped."""
    if timeout <= 0:
        raise asyncio.TimeoutError
    context = contextvars.copy_context()  # keeps the trace ID in the thread's logs
    future = asyncio.get_running_loop().run_in_executor(_executor, context.run, function)
    return await asyncio.wait_for(future, timeout)


class _Query:
    """One request on its way through the pipeline."""

    def __init__(self, body: EdgeQueryRequest, received_at: float):
        self.body = body
        self.deadline = received_at + body.deadline_ms / 1000
        self.source = ReplySource.DEFAULT
        self.intent_id: Optional[str] = None
        self.degraded = False

    def remaining(self) -> float:
        return self.deadline - _clock()

    async def decide(self) -> edge_policy.Decision:
        body = self.body
        if body.risk_hint == "BLOCKED" or edge_policy.is_blocked_utterance(body.utterance):
            self.source = ReplySource.GUARD
            return edge_policy.blocked(
                edge_policy.blocked_reason(body.utterance) or "blocked_hint"
            )
        question = edge_policy.clarify_ambiguous(body.utterance)
        if question:
            self.source = ReplySource.GUARD
            return question

        # A stored intent stands for a single command, so matching a complex
        # utterance would silently drop the rest of it.
        if body.escalation_reason != "complex":
            decision = await self._match_intent()
            if decision:
                return decision
        return await self._ask_llm()

    async def _match_intent(self) -> Optional[edge_policy.Decision]:
        vdb_config = get_config().vdb

        def search():
            # The engine, not VectorService.search(), which turns errors into [].
            vector = embed.encode(self.body.utterance)
            return vdb.engine.search(
                query_vector=vector, top_k=vdb_config.topk, threshold=vdb_config.threshold
            )

        # May use the spare time, but leaves the LLM its limit if the deadline allows.
        spare = self.remaining() - RESPONSE_RESERVE_S
        timeout = min(spare, max(RETRIEVAL_S, spare - LLM_LIMIT_S[self.body.network_state]))
        try:
            hits = await _call(search, timeout)
        except Exception as e:
            logger.warning("Edge retrieval failed", extra={"error_type": type(e).__name__})
            self.degraded = True
            return None
        if not hits:
            return None

        hit = hits[0]
        proposal = edge_policy.INTENT_ACTIONS.get(hit.intent_id)
        template = hit.metadata.get("reply_template")
        if not proposal and not (template and template.strip()):
            return None
        self.source, self.intent_id = ReplySource.INTENT, hit.intent_id
        if proposal:
            return edge_policy.decide([proposal], self.body.risk_hint)
        return edge_policy.read(template_renderer.render(template))

    async def _ask_llm(self) -> edge_policy.Decision:
        llm = _llm_service()
        timeout = min(
            LLM_LIMIT_S[self.body.network_state], self.remaining() - RESPONSE_RESERVE_S
        )
        if llm is None or self.remaining() < LLM_MIN_S:
            return self._fallback()
        try:
            response = await _call(
                lambda: llm.generate_response(
                    self.body.utterance,
                    timeout=timeout,
                    system_prompt=edge_policy.LLM_SYSTEM_PROMPT,
                    use_cache=False,  # the cache would keep utterances without expiry
                ),
                timeout,
            )
            reply_text, proposals = edge_policy.parse_llm_output(response.text)
        except Exception as e:
            logger.warning("Edge LLM call failed", extra={"error_type": type(e).__name__})
            if isinstance(e, edge_policy.CompletionClaimError):
                audit_event(
                    "tool_rejected", outcome="reply_dropped", source=ReplySource.LLM.value,
                    session_id=self.body.session_id, risk_grade="READ",
                    reason_code="completion_claim",
                )
            if self.degraded and self.remaining() > 0:
                # Not only the LLM: retrieval failed too, so nothing could answer.
                raise EdgeError("UNAVAILABLE") from None
            return self._fallback()
        self.source = ReplySource.LLM
        if proposals:
            return edge_policy.decide(proposals, self.body.risk_hint)
        return edge_policy.read(reply_text)

    def _fallback(self) -> edge_policy.Decision:
        self.source, self.degraded = ReplySource.DEFAULT, True
        return edge_policy.read(edge_policy.FALLBACK_REPLY)


def _audit(query: _Query, decision: edge_policy.Decision) -> None:
    """Record what the guardrails refused or asked back. Other answers are not events."""
    if decision.reason_code is None:
        return
    if decision.risk_grade == "BLOCKED":
        event, outcome = "guardrail_blocked", "blocked"
    elif decision.reason_code == "ambiguous_utterance":
        event, outcome = "ambiguous_clarify", "clarified"
    else:
        event, outcome = "tool_rejected", "clarified"
    audit_event(
        event, outcome=outcome, source=query.source.value, session_id=query.body.session_id,
        risk_grade=decision.risk_grade, tool_name=decision.tool_name,
        reason_code=decision.reason_code,
    )


async def _answer(request: Request) -> EdgeQueryResponse:
    _authenticate(request)
    body = await _parse(request)
    query = _Query(body, request.state.received_at)
    decision = await query.decide()
    _audit(query, decision)
    response = EdgeQueryResponse(
        schema_version=SCHEMA_VERSION,
        trace_id=request.state.trace_id,
        request_id=body.request_id,
        reply_text=decision.reply_text,
        intent_id=query.intent_id,
        action=decision.action,
        risk_grade=decision.risk_grade,
        needs_confirmation=decision.risk_grade == "CONFIRM_ACTION",
        follow_up=decision.follow_up,
        source=query.source,
        degraded=query.degraded,
        latency_ms=int((_clock() - request.state.received_at) * 1000),
    )
    if query.remaining() <= 0:
        raise EdgeError("DEADLINE_EXCEEDED")
    logger.info("Edge query answered", extra={
        "utterance_length": len(body.utterance),
        "reply_length": len(response.reply_text),
        "escalation_reason": body.escalation_reason,
        "network_state": body.network_state,
        "risk_grade": response.risk_grade,
        "reply_source": response.source.value,
        "degraded": response.degraded,
        "latency_ms": response.latency_ms,
    })
    return response


def _error_response(code: str, trace_id: str) -> JSONResponse:
    status, message = ERRORS[code]
    body = EdgeQueryError(
        schema_version=SCHEMA_VERSION,
        trace_id=trace_id,
        error=ErrorDetail(code=code, message=message),
    )
    return JSONResponse(
        body.model_dump(mode="json"),
        status_code=status,
        headers={"WWW-Authenticate": "Bearer"} if status == 401 else None,
    )


@router.post(
    "/query",
    response_model=EdgeQueryResponse,
    responses={
        status: {"model": EdgeQueryError, "description": code}
        for code, (status, _) in ERRORS.items() if code != "RATE_LIMITED"
    },
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": EdgeQueryRequest.model_json_schema()}},
        },
    },
)
async def edge_query(request: Request):
    """
    Interpret an utterance the edge could not handle on its own.

    The body is parsed here instead of by FastAPI so that authentication comes
    first and every failure has the contract's error body.
    """
    try:
        response = await _answer(request)
        return JSONResponse(response.model_dump(mode="json"))
    except EdgeError as e:
        code = e.code
    except Exception as e:
        # The type only: exception text can contain the utterance.
        logger.error("Edge query failed", extra={"error_type": type(e).__name__})
        code = "INTERNAL"
    logger.warning("Edge query rejected", extra={"error_code": code})
    return _error_response(code, request.state.trace_id)
