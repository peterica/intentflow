"""Logging module for IntentFlow structured logging and distributed tracing."""

from .structured_logger import setup_logging, get_logger, audit_event
from .trace_context import (
    TraceContext,
    get_trace_id,
    set_trace_id,
    generate_trace_id,
    init_request,
    clear_context,
    start_span,
    get_current_span,
    get_span_id
)

__all__ = [
    "setup_logging",
    "get_logger",
    "audit_event",
    "TraceContext",
    "get_trace_id",
    "set_trace_id",
    "generate_trace_id",
    "init_request",
    "clear_context",
    "start_span",
    "get_current_span",
    "get_span_id",
]
