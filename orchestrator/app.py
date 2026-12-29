from fastapi import FastAPI, HTTPException, UploadFile, WebSocket, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
import time

from orchestrator.edge_context import session_ttl_s
from orchestrator.router_voice import router as voice_router, _require_voice_auth, warn_if_open
from orchestrator.router_edge import router as edge_router, llm_max_in_flight, warn_if_no_api_keys
from orchestrator.router_tools import router as tools_router
from orchestrator.config import get_config
from orchestrator.log_system import setup_logging, init_request, clear_context, get_logger

# Setup structured logging
setup_logging(
    level="INFO",
    log_format="json",
    log_file="logs/orchestrator.log",
    include_trace=True,
    redact_sensitive=True
)

logger = get_logger(__name__)

# Load and validate configuration
config = get_config()
logger.info("Configuration loaded", extra={
    "stt_backend": config.stt.backend,
    "llm_backend": config.llm.backend,
    "tts_backend": config.tts.backend
})
warn_if_no_api_keys()
warn_if_open()
llm_max_in_flight()  # an invalid value stops the start, not a request
session_ttl_s()

app = FastAPI(
    title="IntentFlow Orchestrator",
    description="Voice-based intent recognition and response system",
    version="0.1.0"
)

# Logging middleware with trace context
@app.middleware("http")
async def logging_middleware(request: Request, call_next):
    """Add trace context and request/response logging."""
    # The edge deadline counts from here, before authentication and body parsing.
    request.state.received_at = time.monotonic()
    trace_id, request_id = init_request(request.headers.get("X-Trace-Id"))
    request.state.trace_id = trace_id
    start_time = time.time()

    logger.info("Request started", extra={
        "method": request.method,
        "url": str(request.url),
        "client": request.client.host if request.client else None
    })

    try:
        if request.method == "POST" and request.url.path == "/voice/infer":
            # Starlette parses the body before route dependencies. Authenticate
            # here so malformed or large unauthenticated bodies are rejected first.
            try:
                _require_voice_auth(request)
            except HTTPException as exc:
                response = JSONResponse(
                    status_code=exc.status_code,
                    content={"detail": exc.detail},
                    headers=exc.headers,
                )
            else:
                response = await call_next(request)
        else:
            response = await call_next(request)
        duration_ms = (time.time() - start_time) * 1000

        logger.info("Request completed", extra={
            "method": request.method,
            "url": str(request.url),
            "status_code": response.status_code,
            "duration_ms": round(duration_ms, 2)
        })

        response.headers["X-Trace-Id"] = trace_id
        return response
    except Exception as e:
        duration_ms = (time.time() - start_time) * 1000
        logger.error("Request failed", extra={
            "method": request.method,
            "url": str(request.url),
            "duration_ms": round(duration_ms, 2),
            "error": str(e)
        }, exc_info=True)
        raise
    finally:
        clear_context()

@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Starlette's default 500 response, which bypasses the middleware, plus the trace ID."""
    return PlainTextResponse(
        "Internal Server Error",
        status_code=500,
        headers={"X-Trace-Id": request.state.trace_id}
    )

@app.get("/health")
def health():
    """Health check endpoint"""
    return {
        "ok": True,
        "service": "IntentFlow Orchestrator",
        "version": "0.1.0"
    }

@app.get("/metrics")
def metrics():
    """Prometheus metrics. Public like /health; labels hold no personal data."""
    return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

@app.get("/config")
def get_config_info():
    """Get current configuration (non-sensitive info only)"""
    return {
        "vdb": {
            "host": config.vdb.host,
            "collection": config.vdb.collection,
            "topk": config.vdb.topk,
            "threshold": config.vdb.threshold,
        },
        "stt": {
            "backend": config.stt.backend,
            "model": config.stt.model,
        },
        "embedding": {
            "dim": config.embedding.dim,
        },
        "llm": {
            "backend": config.llm.backend,
            "model": config.llm.model,
        },
        "tts": {
            "backend": config.tts.backend,
        },
        "api": {
            "host": config.api.host,
            "port": config.api.port,
        }
    }

app.include_router(voice_router, prefix="/voice")
app.include_router(edge_router, prefix="/v1/edge")
app.include_router(tools_router, prefix="/v1/tools")
