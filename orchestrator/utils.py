import os
import json
from typing import Dict, Any

from orchestrator.config import get_llm_model, get_llm_provider

def load_config() -> Dict[str, Any]:
    """환경변수에서 설정 로드"""
    return {
        "vdb": {
            "host": os.getenv("VDB_HOST", "http://weaviate"),
            "port": int(os.getenv("VDB_PORT", "8080")),
            "collection": os.getenv("VDB_COLLECTION", "intents")
        },
        "stt": {
            "backend": os.getenv("STT_BACKEND", "faster-whisper"),
            "model": os.getenv("WHISPER_MODEL", "large-v3"),
            "compute": os.getenv("STT_COMPUTE", "int8_float16")
        },
        "embedding": {
            "model_path": os.getenv("EMB_MODEL_PATH", "/models/bge-small-ko.onnx"),
            "dim": int(os.getenv("EMB_DIM", "384"))
        },
        "llm": {
            "backend": get_llm_provider(),
            "model": get_llm_model(get_llm_provider()),
            "max_tokens": int(os.getenv("LLM_MAX_TOKENS", "512")),
            "temperature": float(os.getenv("LLM_TEMPERATURE", "0.2"))
        },
        "tts": {
            "backend": os.getenv("TTS_BACKEND", "piper"),
            "url": os.getenv("PIPER_URL", "http://piper:8081"),
            "model": os.getenv("PIPER_MODEL", "/voices/ko_KSS.onnx")
        },
        "api": {
            "port": int(os.getenv("API_PORT", "8000"))
        }
    }

def validate_config(config: Dict[str, Any]) -> bool:
    """설정 유효성 검사"""
    required_paths = [
        config["embedding"]["model_path"],
        config["tts"]["model"]
    ]
    
    for path in required_paths:
        if not os.path.exists(path):
            print(f"Warning: {path} not found")
            
    return True
