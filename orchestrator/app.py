from fastapi import FastAPI, UploadFile, WebSocket, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import time

from router_voice import router as voice_router
from config import get_config
from log_system import setup_logging, init_request, clear_context, get_logger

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

app = FastAPI(
    title="IntentFlow Orchestrator",
    description="Voice-based intent recognition and response system",
    version="0.1.0"
)

# CORS middleware for web interface
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allow all origins for development
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Logging middleware with trace context
@app.middleware("http")
async def logging_middleware(request: Request, call_next):
    """Add trace context and request/response logging."""
    trace_id, request_id = init_request()
    start_time = time.time()

    logger.info("Request started", extra={
        "method": request.method,
        "url": str(request.url),
        "client": request.client.host if request.client else None
    })

    try:
        response = await call_next(request)
        duration_ms = (time.time() - start_time) * 1000

        logger.info("Request completed", extra={
            "method": request.method,
            "url": str(request.url),
            "status_code": response.status_code,
            "duration_ms": round(duration_ms, 2)
        })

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

@app.get("/health")
def health():
    """Health check endpoint"""
    return {
        "ok": True,
        "service": "IntentFlow Orchestrator",
        "version": "0.1.0"
    }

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
