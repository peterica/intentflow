"""
Tests for logging system.

Tests cover:
- Trace context management
- Structured logging
- JSON formatting
- Sensitive data redaction
- Log rotation
- Trace ID propagation
"""

import pytest
import logging
import json
import sys
from pathlib import Path
from io import StringIO

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from log_system.trace_context import (
    TraceContext,
    generate_trace_id,
    set_trace_id,
    get_trace_id,
    init_request,
    clear_context
)
from log_system.structured_logger import (
    setup_logging,
    get_logger,
    StructuredFormatter,
    TextFormatter,
    SensitiveDataRedactor
)


class TestTraceContext:
    """Test suite for TraceContext."""

    def setup_method(self):
        """Setup test fixtures."""
        # Clear context before each test
        clear_context()

    def test_generate_trace_id(self):
        """Test trace ID generation."""
        trace_id = generate_trace_id()

        assert trace_id is not None
        assert isinstance(trace_id, str)
        assert len(trace_id) == 36  # UUID format: 8-4-4-4-12
        assert trace_id.count('-') == 4

    def test_set_and_get_trace_id(self):
        """Test setting and retrieving trace ID."""
        test_trace_id = "test-trace-123"
        set_trace_id(test_trace_id)

        retrieved_id = get_trace_id()
        assert retrieved_id == test_trace_id

    def test_trace_id_isolation(self):
        """Test that trace IDs are isolated per context."""
        trace_id1 = generate_trace_id()
        set_trace_id(trace_id1)

        assert get_trace_id() == trace_id1

        # Clear and set new ID
        clear_context()
        trace_id2 = generate_trace_id()
        set_trace_id(trace_id2)

        assert get_trace_id() == trace_id2
        assert trace_id1 != trace_id2

    def test_init_request(self):
        """Test request initialization."""
        trace_id, request_id = init_request()

        assert trace_id is not None
        assert request_id is not None
        assert trace_id != request_id
        assert get_trace_id() == trace_id

    def test_clear_context(self):
        """Test clearing context."""
        set_trace_id("test-trace")
        assert get_trace_id() is not None

        clear_context()
        assert get_trace_id() is None

    def test_trace_context_class_methods(self):
        """Test TraceContext class methods."""
        trace_id = TraceContext.generate_trace_id()
        TraceContext.set_trace_id(trace_id)

        retrieved = TraceContext.get_trace_id()
        assert retrieved == trace_id

        TraceContext.clear()
        assert TraceContext.get_trace_id() is None


class TestSensitiveDataRedactor:
    """Test suite for SensitiveDataRedactor."""

    def setup_method(self):
        """Setup test fixtures."""
        self.redactor = SensitiveDataRedactor()

    def test_redact_bearer_token(self):
        """Test Bearer token redaction."""
        message = "Authorization: Bearer abc123def456ghi789"
        redacted = self.redactor.redact(message)

        assert "Bearer [REDACTED]" in redacted
        assert "abc123def456ghi789" not in redacted

    def test_redact_api_key_sk_format(self):
        """Test API key redaction (sk- format)."""
        message = "Using API key sk-1234567890abcdefghij"
        redacted = self.redactor.redact(message)

        assert "sk-[REDACTED]" in redacted
        assert "sk-1234567890abcdefghij" not in redacted

    def test_redact_api_key_parameter(self):
        """Test API key parameter redaction."""
        message = 'api_key="secret123456"'
        redacted = self.redactor.redact(message)

        assert "api_key=[REDACTED]" in redacted
        assert "secret123456" not in redacted

    def test_redact_password(self):
        """Test password redaction."""
        message = "password=mysecretpass123"
        redacted = self.redactor.redact(message)

        assert "password=[REDACTED]" in redacted
        assert "mysecretpass123" not in redacted

    def test_redact_credit_card(self):
        """Test credit card redaction."""
        message = "Card number: 1234 5678 9012 3456"
        redacted = self.redactor.redact(message)

        assert "[CC-REDACTED]" in redacted
        assert "1234 5678 9012 3456" not in redacted

    def test_redact_jwt_token(self):
        """Test JWT token redaction."""
        message = "Token: eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4gRG9lIiwiaWF0IjoxNTE2MjM5MDIyfQ.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
        redacted = self.redactor.redact(message)

        assert "[JWT-REDACTED]" in redacted
        assert "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" not in redacted

    def test_redact_multiple_secrets(self):
        """Test multiple secrets redaction."""
        message = "api_key=secret123 password=pass456 Bearer token789"
        redacted = self.redactor.redact(message)

        assert "secret123" not in redacted
        assert "pass456" not in redacted
        assert "token789" not in redacted
        assert "api_key=[REDACTED]" in redacted
        assert "password=[REDACTED]" in redacted

    def test_no_redaction_needed(self):
        """Test message with no sensitive data."""
        message = "This is a normal log message"
        redacted = self.redactor.redact(message)

        assert redacted == message


class TestStructuredFormatter:
    """Test suite for StructuredFormatter."""

    def setup_method(self):
        """Setup test fixtures."""
        clear_context()
        self.formatter = StructuredFormatter(include_trace=True, redact_sensitive=True)

    def test_json_format_basic(self):
        """Test basic JSON formatting."""
        record = logging.LogRecord(
            name="test.logger",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg="Test message",
            args=(),
            exc_info=None
        )

        formatted = self.formatter.format(record)
        log_entry = json.loads(formatted)

        assert log_entry["level"] == "info"
        assert log_entry["logger"] == "test.logger"
        assert log_entry["message"] == "Test message"
        assert "timestamp" in log_entry

    def test_json_format_with_trace_id(self):
        """Test JSON formatting with trace ID."""
        trace_id = "test-trace-123"
        set_trace_id(trace_id)

        record = logging.LogRecord(
            name="test.logger",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg="Test message",
            args=(),
            exc_info=None
        )

        formatted = self.formatter.format(record)
        log_entry = json.loads(formatted)

        assert log_entry["trace_id"] == trace_id

    def test_json_format_with_extra_fields(self):
        """Test JSON formatting with extra fields."""
        record = logging.LogRecord(
            name="test.logger",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg="Test message",
            args=(),
            exc_info=None
        )

        # Add extra fields
        record.request_id = "req-123"
        record.user_id = "user-456"
        record.duration_ms = 1234

        formatted = self.formatter.format(record)
        log_entry = json.loads(formatted)

        assert log_entry["request_id"] == "req-123"
        assert log_entry["user_id"] == "user-456"
        assert log_entry["duration_ms"] == 1234

    def test_json_format_with_exception(self):
        """Test JSON formatting with exception."""
        try:
            raise ValueError("Test error")
        except ValueError:
            record = logging.LogRecord(
                name="test.logger",
                level=logging.ERROR,
                pathname="",
                lineno=0,
                msg="Error occurred",
                args=(),
                exc_info=sys.exc_info()
            )

        formatted = self.formatter.format(record)
        log_entry = json.loads(formatted)

        assert "exception" in log_entry
        assert log_entry["exception"]["type"] == "ValueError"
        assert log_entry["exception"]["message"] == "Test error"
        assert "traceback" in log_entry["exception"]

    def test_sensitive_data_redaction(self):
        """Test sensitive data redaction in JSON formatter."""
        record = logging.LogRecord(
            name="test.logger",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg="API call with api_key=secret123",
            args=(),
            exc_info=None
        )

        formatted = self.formatter.format(record)
        log_entry = json.loads(formatted)

        assert "secret123" not in log_entry["message"]
        assert "api_key=[REDACTED]" in log_entry["message"]


class TestTextFormatter:
    """Test suite for TextFormatter."""

    def setup_method(self):
        """Setup test fixtures."""
        clear_context()
        self.formatter = TextFormatter(include_trace=True)

    def test_text_format_basic(self):
        """Test basic text formatting."""
        record = logging.LogRecord(
            name="test.logger",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg="Test message",
            args=(),
            exc_info=None
        )

        formatted = self.formatter.format(record)

        assert "[INFO]" in formatted
        assert "[test.logger]" in formatted
        assert "Test message" in formatted

    def test_text_format_with_trace_id(self):
        """Test text formatting with trace ID."""
        trace_id = "test-trace-123"
        set_trace_id(trace_id)

        record = logging.LogRecord(
            name="test.logger",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg="Test message",
            args=(),
            exc_info=None
        )

        formatted = self.formatter.format(record)

        # Should include first 8 chars of trace ID
        assert "[test-tra]" in formatted or "[" + trace_id[:8] + "]" in formatted


class TestLoggingSetup:
    """Test suite for logging setup."""

    def test_setup_logging_defaults(self):
        """Test logging setup with defaults."""
        logger = setup_logging(level="INFO", log_format="json")

        assert logger is not None
        assert logger.level == logging.INFO
        assert len(logger.handlers) > 0

    def test_setup_logging_with_file(self, tmp_path):
        """Test logging setup with file output."""
        log_file = tmp_path / "test.log"

        logger = setup_logging(
            level="DEBUG",
            log_format="json",
            log_file=str(log_file)
        )

        # Write a log message
        logger.info("Test message", extra={"extra_field": "test_value"})

        # Verify file was created
        assert log_file.exists()

        # Read log file
        content = log_file.read_text()
        assert "Test message" in content

    def test_get_logger(self):
        """Test getting a logger instance."""
        logger = get_logger("test.module")

        assert logger is not None
        assert logger.name == "test.module"

    def test_logging_levels(self):
        """Test different log levels."""
        # Setup logging with DEBUG level
        setup_logging(level="DEBUG", log_format="text")

        logger = get_logger("test.levels")

        # Should not raise any exceptions
        logger.debug("Debug message")
        logger.info("Info message")
        logger.warning("Warning message")
        logger.error("Error message")
        logger.critical("Critical message")


class TestLoggingIntegration:
    """Integration tests for logging system."""

    def test_end_to_end_logging(self, tmp_path):
        """Test end-to-end logging with trace context."""
        # Setup logging
        log_file = tmp_path / "integration.log"
        setup_logging(level="INFO", log_format="json", log_file=str(log_file))

        # Initialize request context
        trace_id, request_id = init_request()

        # Get logger and log message
        logger = get_logger("api.request")
        logger.info(
            "Request completed",
            extra={
                "method": "POST",
                "endpoint": "/voice/infer",
                "status_code": 200,
                "duration_ms": 1234
            }
        )

        # Read log file
        content = log_file.read_text()
        lines = content.strip().split('\n')

        # Parse last log entry (the one we just wrote)
        last_entry = json.loads(lines[-1])

        assert last_entry["trace_id"] == trace_id
        assert last_entry["method"] == "POST"
        assert last_entry["endpoint"] == "/voice/infer"
        assert last_entry["status_code"] == 200
        assert last_entry["duration_ms"] == 1234

    def test_logging_with_sensitive_data(self, tmp_path):
        """Test logging with sensitive data redaction."""
        log_file = tmp_path / "sensitive.log"
        setup_logging(
            level="INFO",
            log_format="json",
            log_file=str(log_file),
            redact_sensitive=True
        )

        logger = get_logger("test.security")
        logger.info("API call with api_key=secret123 and password=mypass")

        # Read log file
        content = log_file.read_text()

        # Verify sensitive data was redacted
        assert "secret123" not in content
        assert "mypass" not in content
        assert "api_key=[REDACTED]" in content
        assert "password=[REDACTED]" in content
