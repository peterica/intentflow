"""
Distributed Tracing Context for IntentFlow.

Provides trace ID management for correlating logs across components and requests,
and spans in an OpenTelemetry-compatible form (docs/PHASE3_EVAL_REPORT.md).
Uses contextvars for async-safe thread-local storage.
"""

import logging
import re
import secrets
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterator, Optional


# The X-Trace-Id format of docs/EDGE_CLOUD_CONTRACT.md: lowercase UUID v4.
UUID4_PATTERN = r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"


# Context variable for storing trace ID (async-safe)
_trace_id_var: ContextVar[Optional[str]] = ContextVar('trace_id', default=None)
_request_id_var: ContextVar[Optional[str]] = ContextVar('request_id', default=None)


@dataclass
class Span:
    """
    One timed step of a request.

    Attributes end up in the log: put lengths, grades and reasons there, never an
    utterance, a reply, a token or a slot value.
    """
    name: str
    trace_id: str
    span_id: str
    parent_span_id: Optional[str]
    attributes: dict[str, Any] = field(default_factory=dict)
    duration_ms: Optional[float] = None  # set when the span ends

    def set_attributes(self, **attributes: Any) -> None:
        self.attributes.update(attributes)


# The innermost open span. Each span knows its parent, so nesting needs no list.
_span_var: ContextVar[Optional[Span]] = ContextVar('span', default=None)

_span_logger = logging.getLogger("orchestrator.trace")


class TraceContext:
    """
    Distributed tracing context manager.

    Provides methods to generate, set, and retrieve trace IDs for correlating
    logs and metrics across distributed components.
    """

    @staticmethod
    def generate_trace_id() -> str:
        """
        Generate a new UUID-based trace ID.

        Returns:
            str: New trace ID in UUID format
        """
        return str(uuid.uuid4())

    @staticmethod
    def generate_request_id() -> str:
        """
        Generate a new UUID-based request ID.

        Returns:
            str: New request ID in UUID format
        """
        return str(uuid.uuid4())

    @staticmethod
    def set_trace_id(trace_id: str) -> None:
        """
        Set the current trace ID.

        Args:
            trace_id: Trace ID to set
        """
        _trace_id_var.set(trace_id)

    @staticmethod
    def get_trace_id() -> Optional[str]:
        """
        Get the current trace ID.

        Returns:
            Optional[str]: Current trace ID or None if not set
        """
        return _trace_id_var.get()

    @staticmethod
    def set_request_id(request_id: str) -> None:
        """
        Set the current request ID.

        Args:
            request_id: Request ID to set
        """
        _request_id_var.set(request_id)

    @staticmethod
    def get_request_id() -> Optional[str]:
        """
        Get the current request ID.

        Returns:
            Optional[str]: Current request ID or None if not set
        """
        return _request_id_var.get()

    @staticmethod
    def clear() -> None:
        """Clear trace and request IDs and the current span from context."""
        _trace_id_var.set(None)
        _request_id_var.set(None)
        _span_var.set(None)

    @staticmethod
    def init_request(external_trace_id: Optional[str] = None) -> tuple[str, str]:
        """
        Initialize a new request context with trace and request IDs.

        Args:
            external_trace_id: Trace ID sent by the caller. It is used only if it
                is a lowercase UUID v4; otherwise a new one is generated.

        Returns:
            tuple[str, str]: (trace_id, request_id)
        """
        if external_trace_id and re.fullmatch(UUID4_PATTERN, external_trace_id):
            trace_id = external_trace_id
        else:
            trace_id = TraceContext.generate_trace_id()
        request_id = TraceContext.generate_request_id()

        TraceContext.set_trace_id(trace_id)
        TraceContext.set_request_id(request_id)

        return trace_id, request_id


# Convenience functions for direct access

def generate_trace_id() -> str:
    """Generate a new trace ID."""
    return TraceContext.generate_trace_id()


def generate_request_id() -> str:
    """Generate a new request ID."""
    return TraceContext.generate_request_id()


def set_trace_id(trace_id: str) -> None:
    """Set the current trace ID."""
    TraceContext.set_trace_id(trace_id)


def get_trace_id() -> Optional[str]:
    """Get the current trace ID."""
    return TraceContext.get_trace_id()


def set_request_id(request_id: str) -> None:
    """Set the current request ID."""
    TraceContext.set_request_id(request_id)


def get_request_id() -> Optional[str]:
    """Get the current request ID."""
    return TraceContext.get_request_id()


def clear_context() -> None:
    """Clear trace and request context."""
    TraceContext.clear()


def init_request(external_trace_id: Optional[str] = None) -> tuple[str, str]:
    """Initialize a new request context, keeping a valid caller trace ID."""
    return TraceContext.init_request(external_trace_id)


# Spans

def get_current_span() -> Optional[Span]:
    """Get the innermost open span."""
    return _span_var.get()


def get_span_id() -> Optional[str]:
    """Get the ID of the innermost open span."""
    span = _span_var.get()
    return span.span_id if span else None


@contextmanager
def start_span(name: str, attributes: Optional[dict[str, Any]] = None) -> Iterator[Span]:
    """
    Time a step and log it as one JSON line when it ends.

    The span is a child of the current one. A worker thread needs a copy of the
    caller's context for that (contextvars.copy_context). If the caller has given
    up waiting, the thread still logs its span, after the parent's.
    """
    parent = _span_var.get()
    span = Span(
        name=name,
        trace_id=get_trace_id() or generate_trace_id(),
        span_id=secrets.token_hex(8),
        parent_span_id=parent.span_id if parent else None,
        attributes=dict(attributes or {}),
    )
    started_at, started = datetime.now(timezone.utc), time.perf_counter()
    token = _span_var.set(span)
    error_type = None
    try:
        yield span
    except BaseException as e:
        error_type = type(e).__name__  # the type only: the text can hold an utterance
        raise
    finally:
        _span_var.reset(token)
        span.duration_ms = round((time.perf_counter() - started) * 1000, 3)
        ended_at = datetime.now(timezone.utc)
        if error_type:
            span.attributes["error_type"] = error_type
        # Nested because a LogRecord has its own `name`; StructuredFormatter puts
        # these fields at the top level.
        _span_logger.info("Span ended", extra={"span": {
            "event": "span",
            "trace_id": span.trace_id,
            "otel_trace_id": span.trace_id.replace("-", ""),
            "span_id": span.span_id,
            "parent_span_id": span.parent_span_id,
            "name": span.name,
            "start_time": started_at.isoformat(),
            "end_time": ended_at.isoformat(),
            "duration_ms": span.duration_ms,
            "attributes": span.attributes,
        }})
