"""
Distributed Tracing Context for IntentFlow.

Provides trace ID management for correlating logs across components and requests.
Uses contextvars for async-safe thread-local storage.
"""

import re
import uuid
from contextvars import ContextVar
from typing import Optional


# The X-Trace-Id format of docs/EDGE_CLOUD_CONTRACT.md: lowercase UUID v4.
UUID4_PATTERN = r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"


# Context variable for storing trace ID (async-safe)
_trace_id_var: ContextVar[Optional[str]] = ContextVar('trace_id', default=None)
_request_id_var: ContextVar[Optional[str]] = ContextVar('request_id', default=None)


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
        """Clear trace and request IDs from context."""
        _trace_id_var.set(None)
        _request_id_var.set(None)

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
