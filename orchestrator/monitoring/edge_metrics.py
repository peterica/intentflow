"""
Prometheus metrics of /v1/edge/query and /v1/tools/execute, served by GET /metrics.

Created once, when this module is imported. Every label takes its value from a
fixed list, so neither an utterance nor a client can add a time series.
"""

from typing import Optional, get_args

from prometheus_client import Counter, Gauge, Histogram

from orchestrator.edge_contract import ErrorCode

STAGES = ("guard", "embed", "search", "llm", "decide", "validate")
# Reason codes of edge_policy.blocked_reason, router_edge._guard and vehicle_tools.authorize.
BLOCK_REASONS = (
    "blocked_pattern", "prompt_injection", "blocked_hint", "unsupported_command", "unknown_tool",
)
# Error codes of the contract (5.1), as router_edge returns them.
ERROR_CODES = get_args(ErrorCode)

_requests = Counter(
    "edge_query_requests_total",
    "Edge queries. Errors have risk_grade=none and source=error.",
    ["risk_grade", "source", "degraded"],
)
# source=error also counts 400 and 401, which a client causes. The code separates them.
_errors = Counter("edge_query_errors_total", "Edge queries answered with an error", ["code"])
_duration = Histogram(
    "edge_query_duration_seconds",
    "Time from receiving an edge query to its response, without 400 and 401",
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5),
)
_stage_duration = Histogram(
    "edge_stage_duration_seconds",
    "Time per stage of an edge query",
    ["stage"],
    # Includes the budgets of the contract (7.2): 50, 100, 150, 400 and 1200 ms.
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.15, 0.2, 0.4, 0.8, 1.2, 2.0, 5.0),
)
_blocked = Counter(
    "edge_guardrail_blocked_total", "Requests refused by a guardrail", ["reason"]
)
_degraded = Counter("edge_degraded_total", "Edge queries answered with degraded=true")
_llm_busy = Counter(
    "edge_llm_busy_total", "Edge queries that skipped the LLM because of EDGE_LLM_MAX_IN_FLIGHT"
)
_circuit_open = Gauge("edge_llm_circuit_open", "Ollama circuit state (0 closed, 1 open)")
_unreachable = Counter("edge_llm_unreachable_total", "Ollama connection failures", ["reason"])
_circuit_skipped = Counter("edge_llm_circuit_skipped_total", "LLM calls skipped by the circuit")
_tools = Counter("tool_executions_total", "Mock tool requests", ["tool", "outcome"])

# Start at 0, so that the first event is visible to rate() and increase().
for _stage in STAGES:
    _stage_duration.labels(_stage)
for _reason in BLOCK_REASONS:
    _blocked.labels(_reason)
for _code in ERROR_CODES:
    _errors.labels(_code)
for _reason in ("connect_refused", "connect_timeout", "http_5xx"):
    _unreachable.labels(_reason)


def count_answer(risk_grade: str, source: str, degraded: bool) -> None:
    _requests.labels(risk_grade, source, str(degraded).lower()).inc()
    if degraded:
        _degraded.inc()


def count_llm_busy() -> None:
    _llm_busy.inc()


def set_circuit_open(opened: bool) -> None:
    _circuit_open.set(int(opened))


def count_unreachable(reason: str) -> None:
    _unreachable.labels(reason).inc()


def count_circuit_skipped() -> None:
    _circuit_skipped.inc()


def count_error(code: str) -> None:
    """`code` is one of ERROR_CODES."""
    _requests.labels("none", "error", "false").inc()
    _errors.labels(code).inc()


def observe_query(seconds: float) -> None:
    _duration.observe(seconds)


def observe_stage(stage: str, seconds: float) -> None:
    _stage_duration.labels(stage).observe(seconds)


def count_blocked(reason: Optional[str]) -> None:
    _blocked.labels(reason if reason in BLOCK_REASONS else "other").inc()


def count_tool(tool: Optional[str], outcome: str) -> None:
    """`tool` is a registered name, or None for anything else."""
    _tools.labels(tool or "unknown", outcome).inc()
