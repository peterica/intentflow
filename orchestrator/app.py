from fastapi import FastAPI, UploadFile, WebSocket
from fastapi.responses import JSONResponse

from router_voice import router as voice_router
from config import get_config

# Load and validate configuration
config = get_config()

app = FastAPI(
    title="IntentFlow Orchestrator",
    description="Voice-based intent recognition and response system",
    version="0.1.0"
)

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
