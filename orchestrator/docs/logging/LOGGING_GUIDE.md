# Logging Guide

## Overview

IntentFlow logging system provides structured logging with distributed tracing, sensitive data redaction, and flexible output formats.

## Features

- **Structured Logging**: JSON and text output formats
- **Distributed Tracing**: Trace ID and Request ID propagation
- **Sensitive Data Redaction**: Automatic redaction of API keys, passwords, tokens, credit cards
- **Log Rotation**: Automatic log file rotation with configurable size limits
- **Async-Safe**: Uses contextvars for async/await compatibility
- **No External Dependencies**: Built on Python standard library

## Quick Start

### Basic Setup

```python
from orchestrator.log_system import setup_logging, get_logger

# Setup logging with defaults (INFO level, JSON format, stdout)
setup_logging()

# Get a logger
logger = get_logger(__name__)

# Log messages
logger.info("Application started")
logger.error("An error occurred", exc_info=True)
```

### With File Output

```python
setup_logging(
    level="DEBUG",
    log_format="json",
    log_file="logs/app.log",
    max_bytes=100 * 1024 * 1024,  # 100MB
    backup_count=5
)
```

### With Trace Context

```python
from orchestrator.log_system import init_request, get_logger

# Initialize request context (generates trace_id and request_id)
trace_id, request_id = init_request()

# All logs will now include trace_id and request_id
logger = get_logger("api.request")
logger.info("Processing request", extra={
    "method": "POST",
    "endpoint": "/voice/infer",
    "user_id": "user-123"
})
```

## Configuration

### setup_logging() Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| level | str | "INFO" | Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL) |
| log_format | str | "json" | Output format ('json' or 'text') |
| log_file | str | None | Path to log file (None for stdout only) |
| max_bytes | int | 100MB | Maximum log file size before rotation |
| backup_count | int | 5 | Number of backup files to keep |
| include_trace | bool | True | Include trace/request IDs in logs |
| redact_sensitive | bool | True | Redact sensitive data from logs |

### Environment Variables

```bash
# Override configuration via environment variables
export LOG_LEVEL=DEBUG
export LOG_FORMAT=json
export LOG_FILE=/var/log/intentflow.log
```

## Output Formats

### JSON Format

```json
{
  "timestamp": "2025-10-26T04:21:21.792146+00:00",
  "level": "info",
  "logger": "api.request",
  "message": "Request completed",
  "trace_id": "550e8400-e29b-41d4-a716-446655440000",
  "request_id": "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
  "method": "POST",
  "endpoint": "/voice/infer",
  "status_code": 200,
  "duration_ms": 1234
}
```

### Text Format

```
[2025-10-26T04:21:21.792146+00:00] [INFO] [api.request] [550e8400] Request completed
```

## Distributed Tracing

### Manual Trace Management

```python
from orchestrator.log_system import generate_trace_id, set_trace_id, get_trace_id

# Generate and set trace ID
trace_id = generate_trace_id()
set_trace_id(trace_id)

# Get current trace ID
current_trace = get_trace_id()

# Clear context
from orchestrator.log_system import clear_context
clear_context()
```

### Request Context

```python
from orchestrator.log_system import init_request, clear_context

# Initialize new request context
trace_id, request_id = init_request()

try:
    # Process request
    logger.info("Processing", extra={"user_id": "user-123"})
finally:
    # Clean up context
    clear_context()
```

### Async Context Propagation

```python
import asyncio
from orchestrator.log_system import init_request, get_logger

async def handle_request():
    # Initialize context
    trace_id, request_id = init_request()

    logger = get_logger("async.handler")
    logger.info("Start async processing")

    # Trace ID is automatically propagated to async tasks
    await process_data()

    logger.info("Async processing complete")

async def process_data():
    logger = get_logger("async.worker")
    # Same trace_id is available here
    logger.info("Processing data")
```

## Sensitive Data Redaction

### Automatic Redaction

The logging system automatically redacts:

- **Bearer tokens**: `Bearer abc123` → `Bearer [REDACTED]`
- **API keys**: `sk-1234567890abcdef` → `sk-[REDACTED]`
- **API key parameters**: `api_key="secret"` → `api_key=[REDACTED]`
- **AWS keys**: `AKIAIOSFODNN7EXAMPLE` → `AKIA[REDACTED]`
- **Passwords**: `password=mysecret` → `password=[REDACTED]`
- **Credit cards**: `1234 5678 9012 3456` → `[CC-REDACTED]`
- **JWT tokens**: `eyJhbGc...` → `[JWT-REDACTED]`

### Example

```python
logger.info("API call with api_key=secret123 and password=mypass")
# Output: "API call with api_key=[REDACTED] and password=[REDACTED]"
```

### Disable Redaction

```python
setup_logging(redact_sensitive=False)
```

## Specialized Loggers

### API Request Logger

```python
from orchestrator.log_system import get_api_logger

logger = get_api_logger()
logger.info("API request", extra={
    "method": "POST",
    "endpoint": "/api/endpoint",
    "status_code": 200,
    "duration_ms": 123
})
```

### Pipeline Component Logger

```python
from orchestrator.log_system import get_pipeline_logger

logger = get_pipeline_logger("stt")  # component: stt, embedding, vector_search, tts, llm
logger.info("STT processing", extra={"audio_duration": 5.2})
```

### Error Logger

```python
from orchestrator.log_system import get_error_logger

logger = get_error_logger()
try:
    # Operation
    pass
except Exception as e:
    logger.error("Operation failed", exc_info=True)
```

### Security Logger

```python
from orchestrator.log_system import get_security_logger

logger = get_security_logger()
logger.warning("Invalid authentication attempt", extra={
    "ip_address": "192.168.1.100",
    "user_id": "user-123"
})
```

## Best Practices

### 1. Use Appropriate Log Levels

```python
logger.debug("Detailed diagnostic information")
logger.info("General information about progress")
logger.warning("Something unexpected but not critical")
logger.error("Error that needs attention")
logger.critical("Severe error requiring immediate action")
```

### 2. Include Context with Extra Fields

```python
# Good - includes context
logger.info("Request processed", extra={
    "request_id": req_id,
    "duration_ms": duration,
    "status_code": 200
})

# Avoid - lacks context
logger.info("Request processed")
```

### 3. Use Trace Context for Requests

```python
@app.route("/api/endpoint")
def endpoint():
    trace_id, request_id = init_request()
    try:
        # Processing with automatic trace propagation
        result = process_request()
        return result
    finally:
        clear_context()
```

### 4. Log Exceptions with Stack Traces

```python
try:
    risky_operation()
except Exception:
    logger.error("Operation failed", exc_info=True)  # Includes full stack trace
```

### 5. Avoid Logging Sensitive Data

```python
# Automatic redaction handles most cases, but be cautious
logger.info(f"User data: {user_data}")  # May contain sensitive info

# Better - log only non-sensitive fields
logger.info("User action", extra={
    "user_id": user.id,
    "action": action
})
```

## Integration Examples

### FastAPI Integration

```python
from fastapi import FastAPI, Request
from orchestrator.log_system import setup_logging, init_request, clear_context, get_logger

app = FastAPI()
setup_logging(level="INFO", log_format="json", log_file="logs/api.log")

@app.middleware("http")
async def logging_middleware(request: Request, call_next):
    trace_id, request_id = init_request()
    logger = get_logger("api.middleware")

    logger.info("Request started", extra={
        "method": request.method,
        "url": str(request.url)
    })

    try:
        response = await call_next(request)
        logger.info("Request completed", extra={
            "status_code": response.status_code
        })
        return response
    finally:
        clear_context()
```

### Celery Task Integration

```python
from celery import Task
from orchestrator.log_system import init_request, clear_context, get_logger

class LoggingTask(Task):
    def __call__(self, *args, **kwargs):
        trace_id, request_id = init_request()
        logger = get_logger(f"celery.{self.name}")

        logger.info("Task started", extra={"task_args": args})
        try:
            result = super().__call__(*args, **kwargs)
            logger.info("Task completed")
            return result
        except Exception:
            logger.error("Task failed", exc_info=True)
            raise
        finally:
            clear_context()
```

## Performance Considerations

- **JSON Format**: Slightly slower than text format due to serialization
- **Sensitive Data Redaction**: Minimal overhead (regex operations on log messages)
- **Log Rotation**: Handled efficiently by Python's RotatingFileHandler
- **Async Safety**: contextvars have minimal performance impact

## Troubleshooting

### Logs Not Appearing

```python
# Check log level
setup_logging(level="DEBUG")  # Ensure level is appropriate

# Verify logger name
logger = get_logger(__name__)  # Use module name
```

### Trace ID Not Propagating

```python
# Ensure init_request() is called
trace_id, request_id = init_request()

# Verify trace context is set
from orchestrator.log_system import get_trace_id
print(f"Current trace: {get_trace_id()}")
```

### Log File Not Rotating

```python
# Check file permissions
setup_logging(log_file="/var/log/app.log")  # Ensure write permission

# Verify rotation settings
setup_logging(
    max_bytes=10 * 1024 * 1024,  # 10MB
    backup_count=3
)
```

## Migration Guide

### From Print Statements

```python
# Before
print(f"Processing request {request_id}")

# After
logger.info("Processing request", extra={"request_id": request_id})
```

### From Basic Logging

```python
# Before
import logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# After
from orchestrator.log_system import setup_logging, get_logger
setup_logging(level="INFO", log_format="json")
logger = get_logger(__name__)
```

### Adding Trace Context

```python
# Before
def process_request(request):
    logger.info("Processing")
    return result

# After
def process_request(request):
    trace_id, request_id = init_request()
    try:
        logger.info("Processing", extra={"trace_id": trace_id})
        return result
    finally:
        clear_context()
```

## Reference

### Log Levels

| Level | Numeric Value | Usage |
|-------|---------------|-------|
| DEBUG | 10 | Detailed diagnostic information |
| INFO | 20 | General informational messages |
| WARNING | 30 | Warning messages for unexpected situations |
| ERROR | 40 | Error messages for failures |
| CRITICAL | 50 | Critical failures requiring immediate action |

### Extra Field Guidelines

Use structured extra fields for:
- Request/response metadata
- Performance metrics (duration, size)
- Business context (user_id, entity_id)
- Technical details (component, operation)

Avoid:
- Sensitive data (passwords, tokens) - redactor handles these
- Large objects (serialize to summaries)
- Redundant information (already in message)
