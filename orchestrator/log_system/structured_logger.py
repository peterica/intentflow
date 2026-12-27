"""
Structured Logging for IntentFlow.

Provides JSON-formatted structured logging with:
- Automatic trace ID injection
- Sensitive data redaction
- Log rotation
- Multiple output formats (JSON, text)
"""

import logging
import logging.handlers
import os
import re
import sys
import json
from pathlib import Path
from typing import Any, Dict, Optional
from datetime import datetime, timezone

from .trace_context import get_trace_id, get_request_id


class SensitiveDataRedactor:
    """
    Redacts sensitive data from log messages.

    Patterns for:
    - API keys (Bearer tokens, sk-*, api_key=)
    - Credit card numbers
    - Email addresses (optional)
    - IP addresses (optional)
    - Custom patterns
    """

    def __init__(self):
        """Initialize redaction patterns."""
        self.patterns = [
            # API keys and tokens
            (re.compile(r'Bearer\s+[A-Za-z0-9\-._~+/]+=*', re.IGNORECASE), 'Bearer [REDACTED]'),
            (re.compile(r'sk-[A-Za-z0-9]{20,}', re.IGNORECASE), 'sk-[REDACTED]'),
            (re.compile(r'api[_-]?key["\']?\s*[:=]\s*["\']?([A-Za-z0-9\-._~+/]+)["\']?', re.IGNORECASE), 'api_key=[REDACTED]'),

            # AWS keys
            (re.compile(r'AKIA[0-9A-Z]{16}'), 'AKIA[REDACTED]'),

            # Credit card numbers (basic pattern)
            (re.compile(r'\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b'), '[CC-REDACTED]'),

            # Passwords
            (re.compile(r'password["\']?\s*[:=]\s*["\']?([^\s"\']+)["\']?', re.IGNORECASE), 'password=[REDACTED]'),

            # JWT tokens
            (re.compile(r'eyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+'), '[JWT-REDACTED]'),
        ]

    def redact(self, message: str) -> str:
        """
        Redact sensitive data from message.

        Args:
            message: Original log message

        Returns:
            str: Redacted message
        """
        redacted = message
        for pattern, replacement in self.patterns:
            redacted = pattern.sub(replacement, redacted)
        return redacted


class StructuredFormatter(logging.Formatter):
    """
    Custom formatter for structured JSON logging.

    Outputs logs in JSON format with:
    - Timestamp (ISO 8601)
    - Log level
    - Logger name
    - Trace ID (if available)
    - Request ID (if available)
    - Message
    - Extra fields
    - Exception info (if present)
    """

    def __init__(self, include_trace: bool = True, redact_sensitive: bool = True):
        """
        Initialize structured formatter.

        Args:
            include_trace: Include trace/request IDs in logs
            redact_sensitive: Redact sensitive data from logs
        """
        super().__init__()
        self.include_trace = include_trace
        self.redact_sensitive = redact_sensitive
        self.redactor = SensitiveDataRedactor() if redact_sensitive else None

    def format(self, record: logging.LogRecord) -> str:
        """
        Format log record as JSON.

        Args:
            record: Log record to format

        Returns:
            str: JSON-formatted log entry
        """
        # Base log entry
        log_entry: Dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }

        # Add trace context if enabled
        if self.include_trace:
            trace_id = get_trace_id()
            request_id = get_request_id()

            if trace_id:
                log_entry["trace_id"] = trace_id
            if request_id:
                log_entry["request_id"] = request_id

        # Add extra fields from record
        # Skip standard logging attributes
        skip_attrs = {
            'name', 'msg', 'args', 'created', 'filename', 'funcName', 'levelname',
            'levelno', 'lineno', 'module', 'msecs', 'message', 'pathname', 'process',
            'processName', 'relativeCreated', 'thread', 'threadName', 'exc_info',
            'exc_text', 'stack_info', 'asctime'
        }

        for key, value in record.__dict__.items():
            if key not in skip_attrs and not key.startswith('_'):
                log_entry[key] = value
        if isinstance(log_entry.get("span"), dict):
            log_entry.update(log_entry.pop("span"))

        # Add exception info if present
        if record.exc_info:
            log_entry["exception"] = {
                "type": record.exc_info[0].__name__ if record.exc_info[0] else None,
                "message": str(record.exc_info[1]) if record.exc_info[1] else None,
                "traceback": self.formatException(record.exc_info) if record.exc_info else None
            }

        # Redact sensitive data if enabled
        if self.redact_sensitive and self.redactor:
            # Redact message
            log_entry["message"] = self.redactor.redact(log_entry["message"])

            # Redact exception message if present
            if "exception" in log_entry and log_entry["exception"].get("message"):
                log_entry["exception"]["message"] = self.redactor.redact(
                    log_entry["exception"]["message"]
                )

        return json.dumps(log_entry)


class TextFormatter(logging.Formatter):
    """
    Human-readable text formatter with trace ID.

    Format: [timestamp] [level] [logger] [trace_id] message
    """

    def __init__(self, include_trace: bool = True):
        """
        Initialize text formatter.

        Args:
            include_trace: Include trace ID in output
        """
        super().__init__()
        self.include_trace = include_trace

    def format(self, record: logging.LogRecord) -> str:
        """
        Format log record as text.

        Args:
            record: Log record to format

        Returns:
            str: Formatted log line
        """
        timestamp = datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat()
        level = record.levelname
        logger = record.name
        message = record.getMessage()

        parts = [f"[{timestamp}]", f"[{level}]", f"[{logger}]"]

        # Add trace ID if available and enabled
        if self.include_trace:
            trace_id = get_trace_id()
            if trace_id:
                parts.append(f"[{trace_id[:8]}]")

        parts.append(message)

        # Add exception info if present
        if record.exc_info:
            parts.append("\n" + self.formatException(record.exc_info))

        return " ".join(parts)


def setup_logging(
    level: str = "INFO",
    log_format: str = "json",
    log_file: Optional[str] = None,
    max_bytes: int = 100 * 1024 * 1024,  # 100MB
    backup_count: int = 5,
    include_trace: bool = True,
    redact_sensitive: bool = True
) -> logging.Logger:
    """
    Setup structured logging for the application.

    Args:
        level: Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_format: Output format ('json' or 'text')
        log_file: Path to log file (None for stdout only)
        max_bytes: Maximum log file size before rotation
        backup_count: Number of backup files to keep
        include_trace: Include trace/request IDs in logs
        redact_sensitive: Redact sensitive data from logs

    Returns:
        logging.Logger: Configured root logger
    """
    # Get log level from environment or parameter
    log_level = os.getenv('LOG_LEVEL', level).upper()
    log_format = os.getenv('LOG_FORMAT', log_format).lower()
    log_file = os.getenv('LOG_FILE', log_file)

    # Parse log level
    numeric_level = getattr(logging, log_level, logging.INFO)

    # Get root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)

    # Remove existing handlers
    root_logger.handlers.clear()

    # Choose formatter
    if log_format == 'json':
        formatter = StructuredFormatter(
            include_trace=include_trace,
            redact_sensitive=redact_sensitive
        )
    else:
        formatter = TextFormatter(include_trace=include_trace)

    # Console handler (stdout)
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(numeric_level)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    # File handler with rotation (if log file specified)
    if log_file:
        # Create log directory if it doesn't exist
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)

        # Rotating file handler
        file_handler = logging.handlers.RotatingFileHandler(
            log_file,
            maxBytes=max_bytes,
            backupCount=backup_count
        )
        file_handler.setLevel(numeric_level)
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)

    # Log initial configuration
    root_logger.info(
        "Logging configured",
        extra={
            "log_level": log_level,
            "log_format": log_format,
            "log_file": log_file,
            "trace_enabled": include_trace,
            "redaction_enabled": redact_sensitive
        }
    )

    return root_logger


def get_logger(name: str) -> logging.Logger:
    """
    Get a logger instance with the given name.

    Args:
        name: Logger name (typically __name__)

    Returns:
        logging.Logger: Logger instance
    """
    return logging.getLogger(name)


# Convenience functions for common log categories

def get_api_logger() -> logging.Logger:
    """Get logger for API requests."""
    return get_logger("api.request")


def get_pipeline_logger(component: str) -> logging.Logger:
    """
    Get logger for pipeline component.

    Args:
        component: Component name (stt, embedding, vector_search, tts, llm)

    Returns:
        logging.Logger: Pipeline component logger
    """
    return get_logger(f"pipeline.{component}")


def get_error_logger() -> logging.Logger:
    """Get logger for errors."""
    return get_logger("error.system")


def get_security_logger() -> logging.Logger:
    """Get logger for security events."""
    return get_logger("security.auth")


def audit_event(
    event: str,
    *,
    outcome: str,
    source: str,
    session_id: Optional[str] = None,
    risk_grade: Optional[str] = None,
    tool_name: Optional[str] = None,
    reason_code: Optional[str] = None,
    slot_names: Optional[list] = None,
) -> None:
    """
    Write one guardrail or tool event to the "security.audit" logger.

    The fixed parameters are the point: there is no place for an utterance, a
    reply, a token or a slot value. Pass `tool_name` only for registered tools; an
    unknown name is free text from an LLM or a client.
    """
    get_logger("security.audit").info("Security audit", extra={
        "event": event,
        "trace_id": get_trace_id(),
        "session_id": session_id,
        "risk_grade": risk_grade,
        "tool_name": tool_name,
        "reason_code": reason_code,
        "source": source,
        "outcome": outcome,
        "slot_names": slot_names or [],
    })
