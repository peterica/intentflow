"""
Edge Query Router - POST /v1/edge/query (docs/EDGE_CLOUD_CONTRACT.md)

Safety rules -> embedding -> vector search -> LLM -> graded, validated response,
all within the deadline the edge sends. The cloud only interprets the utterance;
the edge executes.
"""

import asyncio
import contextlib
import contextvars
import functools
import os
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from orchestrator import (
    edge_context, edge_disambiguation, edge_policy, edge_utterance, template_renderer
)
from orchestrator.bearer_auth import bearer_matches
from orchestrator.config import get_config
from orchestrator.edge_contract import (
    ERRORS, SCHEMA_VERSION, EdgeQueryError, EdgeQueryRequest, EdgeQueryResponse, ErrorDetail,
    ReplySource
)
from orchestrator.log_system import audit_event, get_logger, start_span
from orchestrator.log_system.trace_context import Span
from orchestrator.monitoring import edge_metrics
from orchestrator.router_voice import embed, fallback_handler, vdb
from orchestrator.svc_llm import LLMService, LLMTimeoutError

logger = get_logger(__name__)

router = APIRouter()

API_KEYS_ENV = "EDGE_API_KEYS"
MAX_IN_FLIGHT_ENV = "EDGE_LLM_MAX_IN_FLIGHT"
DEFAULT_MAX_IN_FLIGHT = 2  # decided in issue #52 for one local Ollama

# Time budget in seconds (contract 7.2). Measured under load in docs/PHASE13_LOAD_TEST.md.
MAX_DEADLINE_S = 2.0
RETRIEVAL_S = 0.150 + 0.150  # embedding + vector search
# No entry: the LLM is not called. Neither model measured in docs/PHASE6_MODEL_BUDGET.md
# answers within the time a DEGRADED request has.
LLM_LIMIT_S = {"ONLINE": 1.200}
RESPONSE_RESERVE_S = 0.100
LLM_MIN_S = 0.200

# Blocking calls run here so that an abandoned one cannot hold up the event loop
# or the default executor.
_executor = ThreadPoolExecutor(max_workers=16, thread_name_prefix="edge-query")

_clock = time.monotonic

# The last action of each session. Looked up at call time so that a test can replace the clock.
contexts = edge_context.ContextStore(clock=lambda: _clock())

# LLM calls that are running or waiting in Ollama's queue. Only touched on the event loop.
_llm_in_flight = 0

# Off only in the "before" run of orchestrator/eval.
DISAMBIGUATION_ENABLED = True

_STAGE_SPANS = {
    "guard": "guardrail.input",
    "embed": "retrieval.embed",
    "search": "retrieval.search",
    "llm": "llm.generate",
    "decide": "policy.decide",
    "validate": "response.validate",
}


@contextlib.contextmanager
def _stage(stage: str, **attributes: Any):
    """A child span of the request whose duration is also a Prometheus sample."""
    span = None
    try:
        with start_span(_STAGE_SPANS[stage], attributes) as span:
            yield span
    finally:
        edge_metrics.observe_stage(stage, span.duration_ms / 1000)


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


def llm_max_in_flight() -> int:
    """
    LLM calls allowed at the same time in this process; 0 means no limit.

    Ollama works on one call at a time, so a call too many only waits for its own timeout.
    It is better to give that driver the fallback at once (docs/PHASE15_LLM_LATENCY.md).
    """
    limit = int(os.getenv(MAX_IN_FLIGHT_ENV) or DEFAULT_MAX_IN_FLIGHT)
    if limit < 0:
        raise ValueError(f"{MAX_IN_FLIGHT_ENV} must not be negative")
    return limit


def _authenticate(request: Request) -> None:
    """Check the Bearer token against every key. No configured key means no access."""
    if not bearer_matches(request, _api_keys()):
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
        self.partial = False  # the LLM ran out of time after some complete sentences
        self.follow_up_kind: Optional[str] = None  # set if the context explained the utterance

    def remaining(self) -> float:
        return self.deadline - _clock()

    async def decide(self) -> edge_policy.Decision:
        with _stage("guard") as span:
            decision = self._guard()
            span.set_attributes(reason_code=decision.reason_code if decision else None)
        if decision:
            return decision

        decision = self._follow_up()
        if decision:
            return decision

        # A stored intent stands for a single command, so matching a complex
        # utterance would silently drop the rest of it.
        if self.body.escalation_reason != "complex":
            decision = await self._match_intent()
            if decision:
                return decision
        return await self._ask_llm()

    def _guard(self) -> Optional[edge_policy.Decision]:
        body = self.body
        if body.risk_hint == "BLOCKED" or edge_policy.is_blocked_utterance(body.utterance):
            self.source = ReplySource.GUARD
            return edge_policy.blocked(
                edge_policy.blocked_reason(body.utterance) or "blocked_hint"
            )
        # One part of several cannot be done at all. The model often takes longer than the
        # limit to say so (docs/PHASE10_SAFETY_FIXES.md).
        if body.escalation_reason == "complex" and edge_utterance.unsupported_request(body.utterance):
            self.source = ReplySource.GUARD
            return edge_policy.blocked("unsupported_command")
        question = edge_policy.clarify_ambiguous(body.utterance)
        if question:
            self.source = ReplySource.GUARD
        return question

    def _follow_up(self) -> Optional[edge_policy.Decision]:
        """The answer if the utterance only makes sense after the last action."""
        try:
            resolved = edge_context.resolve(
                contexts.get(self.body.session_id), self.body.utterance, self.body.risk_hint
            )
        except Exception as e:
            logger.warning("Edge context not read", extra={"error_type": type(e).__name__})
            return None
        if resolved is None:
            return None
        self.source, self.follow_up_kind = ReplySource.GUARD, resolved.kind
        return resolved.decision

    def remember(self, decision: Optional[edge_policy.Decision]) -> None:
        """Keep the action for the next utterance. A failure must not cost the answer."""
        try:
            contexts.update(self.body.session_id, lambda context: edge_context.advance(
                context, decision, self.intent_id, self.follow_up_kind
            ))
        except Exception as e:
            logger.warning("Edge context not kept", extra={"error_type": type(e).__name__})

    def _decide(self, proposals: list[dict[str, Any]]) -> edge_policy.Decision:
        """Correct a mistaken navigation proposal, then apply the permission rules."""
        with _stage("decide", proposal_count=len(proposals)) as span:
            decision = None
            if DISAMBIGUATION_ENABLED:
                proposals, decision, change = edge_disambiguation.correct(
                    self.body.utterance, proposals
                )
                span.set_attributes(disambiguation=change)
            decision = decision or edge_policy.decide(proposals, self.body.risk_hint)
            if DISAMBIGUATION_ENABLED:
                decision, question = edge_disambiguation.question_action(
                    self.body.utterance, self.body.escalation_reason, decision
                )
                if question:
                    span.set_attributes(disambiguation=question)
            span.set_attributes(
                risk_grade=decision.risk_grade, reason_code=decision.reason_code,
                slot_names=sorted(decision.action.slots) if decision.action else [],
            )
            return decision

    async def _match_intent(self) -> Optional[edge_policy.Decision]:
        vdb_config = get_config().vdb

        def search():
            # The engine, not VectorService.search(), which turns errors into [].
            with _stage("embed"):
                vector = embed.encode(self.body.utterance)
            with _stage("search") as span:
                hits = vdb.engine.search(
                    query_vector=vector, top_k=vdb_config.topk, threshold=vdb_config.threshold,
                    query_text=self.body.utterance,
                )
                span.set_attributes(hit_count=len(hits))
                return hits

        # May use the spare time, but leaves the LLM its limit if the deadline allows.
        spare = self.remaining() - RESPONSE_RESERVE_S
        timeout = min(spare, max(RETRIEVAL_S, spare - LLM_LIMIT_S.get(self.body.network_state, 0.0)))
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
            return self._decide([proposal])
        return edge_policy.read(template_renderer.render(template))

    async def _ask_llm(self) -> edge_policy.Decision:
        global _llm_in_flight
        limit = LLM_LIMIT_S.get(self.body.network_state)
        if limit is None:
            if self.degraded:  # retrieval failed too, so nothing could answer
                raise EdgeError("UNAVAILABLE")
            return self._fallback()
        if DISAMBIGUATION_ENABLED:
            question = edge_disambiguation.ask_without_model(self.body.utterance)
            if question:
                self.source = ReplySource.GUARD
                return question
        llm = _llm_service()
        timeout = min(limit, self.remaining() - RESPONSE_RESERVE_S)
        if llm is None or self.remaining() < LLM_MIN_S:
            return self._fallback()
        if isinstance(llm, LLMService) and llm.circuit_open():
            edge_metrics.count_circuit_skipped()
            if self.degraded:
                raise EdgeError("UNAVAILABLE")
            return self._fallback()

        max_in_flight = llm_max_in_flight()
        if max_in_flight and _llm_in_flight >= max_in_flight:
            edge_metrics.count_llm_busy()
            logger.warning("Edge LLM busy", extra={"in_flight": _llm_in_flight})
            if self.degraded:  # retrieval failed too, so nothing could answer
                raise EdgeError("UNAVAILABLE")
            return self._fallback()

        arrived: list[str] = []  # filled by the worker thread while the model writes

        def generate():
            with _stage("llm", timeout_ms=int(timeout * 1000)):
                return llm.generate_response(
                    self.body.utterance,
                    timeout=timeout,
                    system_prompt=edge_policy.LLM_SYSTEM_PROMPT,
                    use_cache=False,  # the cache would keep utterances without expiry
                    on_text=arrived.append,
                )

        try:
            _llm_in_flight += 1
            try:
                # On a timeout Ollama drops the call too: generate() closes the connection.
                response = await _call(generate, timeout)
            finally:
                _llm_in_flight -= 1
            reply_text, proposals = edge_policy.parse_llm_output(response.text)
        except Exception as e:
            logger.warning("Edge LLM call failed", extra={"error_type": type(e).__name__})
            if isinstance(e, (asyncio.TimeoutError, LLMTimeoutError)):
                # Better the sentences that are complete than no answer at all.
                reply = edge_policy.finished_sentences("".join(arrived))
                if reply and self.remaining() > 0:
                    self.source, self.partial = ReplySource.LLM, True
                    return edge_policy.read(reply)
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
            return self._decide(proposals)
        return edge_policy.read(reply_text)

    def _fallback(self) -> edge_policy.Decision:
        self.source, self.degraded = ReplySource.DEFAULT, True
        return edge_policy.read(edge_policy.FALLBACK_REPLY)


def _audit(query: _Query, decision: edge_policy.Decision) -> None:
    """Record what the guardrails refused or asked back. Other answers are not events."""
    if decision.reason_code is None:
        return
    if decision.risk_grade == "BLOCKED":
        edge_metrics.count_blocked(decision.reason_code)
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


async def _answer(request: Request, root: Span) -> EdgeQueryResponse:
    _authenticate(request)
    body = await _parse(request)
    root.set_attributes(
        session_id=body.session_id,
        escalation_reason=body.escalation_reason,
        network_state=body.network_state,
    )
    query = _Query(body, request.state.received_at)
    answered = None
    try:
        response, answered = await _respond(query, request, root)
    finally:
        # Without an answer the edge runs nothing, but the driver has said something else.
        query.remember(answered)
    return response


async def _respond(
    query: _Query, request: Request, root: Span
) -> tuple[EdgeQueryResponse, edge_policy.Decision]:
    body = query.body
    decision = await query.decide()
    _audit(query, decision)
    with _stage("validate", reply_length=len(decision.reply_text)):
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
    root.set_attributes(
        risk_grade=response.risk_grade,
        source=response.source.value,
        degraded=response.degraded,
        latency_ms=response.latency_ms,
    )
    if query.partial:
        root.set_attributes(llm_partial=True)
    if query.follow_up_kind:
        root.set_attributes(context_follow_up=query.follow_up_kind)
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
    return response, decision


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
    with start_span("edge.query") as root:
        try:
            response = await _answer(request, root)
            result, code = JSONResponse(response.model_dump(mode="json")), None
        except EdgeError as e:
            code = e.code
        except Exception as e:
            # The type only: exception text can contain the utterance.
            logger.error("Edge query failed", extra={"error_type": type(e).__name__})
            code = "INTERNAL"
        if code:
            root.set_attributes(error_code=code)
            logger.warning("Edge query rejected", extra={"error_code": code})
            result = _error_response(code, request.state.trace_id)
    if code:
        edge_metrics.count_error(code)
    else:
        edge_metrics.count_answer(response.risk_grade, response.source.value, response.degraded)
    if code not in ("UNAUTHORIZED", "INVALID_REQUEST"):
        edge_metrics.observe_query(_clock() - request.state.received_at)
    return result
