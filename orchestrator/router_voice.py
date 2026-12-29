"""
Voice Inference Router - B6 Orchestrate API

Full pipeline integration: STT → Embedding → Vector Search → Template Render → TTS

This module orchestrates the complete voice inference workflow:
1. Audio input (base64) → Text (STT)
2. Text → Vector embedding
3. Vector → Intent search (with threshold filtering)
4. Intent → Reply template rendering
5. Reply text → Audio output (TTS)
"""

from fastapi import APIRouter, Depends, HTTPException, Request
import base64
import os
from importlib import import_module
from typing import List, Dict
import threading
import time

from orchestrator import template_renderer
from orchestrator.bearer_auth import bearer_matches
from orchestrator.config import get_config
from orchestrator.schema import VoiceInferRequest, VoiceInferResponse, Candidate
from orchestrator.fallback_handler import get_fallback_handler
from orchestrator.log_system import get_logger

logger = get_logger(__name__)

router = APIRouter()


class _LazyService:
    """
    Creates the wrapped service on first use.

    STT, embedding, vector DB and TTS need model files, optional packages or a
    reachable server, so building them at import time would keep the whole app
    (including /health) from starting. A failed creation is retried on next use.
    The edge router uses the services from worker threads, hence the lock.
    """

    def __init__(self, module: str, class_name: str):
        self._module = module
        self._class_name = class_name
        self._instance = None
        self._lock = threading.Lock()

    def __getattr__(self, name: str):
        # Only called for attributes missing on the wrapper itself. Private and
        # special names are probed by inspection and mocking, not by callers.
        if name.startswith("_"):
            raise AttributeError(name)
        with self._lock:
            if self._instance is None:
                service_class = getattr(import_module(self._module), self._class_name)
                self._instance = service_class()
                logger.info(f"{self._class_name} initialized")
        return getattr(self._instance, name)


# Loads .env into the environment; must run before the settings below are read.
get_config()

stt = _LazyService("orchestrator.svc_stt", "STTService")
embed = _LazyService("orchestrator.svc_embed", "EmbedService")
vdb = _LazyService("orchestrator.svc_vector", "VectorService")
tts = _LazyService("orchestrator.svc_tts", "TTSService")

# Needs no model or connection; creating it here surfaces bad LLM settings at startup.
fallback_handler = get_fallback_handler()

# Configuration
INTENT_THRESH = float(os.getenv("INTENT_THRESH", "0.75"))
INTENT_TOPK = int(os.getenv("INTENT_TOPK", "5"))

logger.info(f"Voice Router configured: threshold={INTENT_THRESH}, topk={INTENT_TOPK}")


def warn_if_open() -> None:
    if not os.getenv("VOICE_API_KEYS", ""):
        logger.warning("VOICE_API_KEYS is not set; /voice/infer accepts requests without a key")


def _require_voice_auth(request: Request) -> None:
    """Preserve the local demo when no voice key is configured."""
    configured = os.getenv("VOICE_API_KEYS", "")
    if not configured:
        return
    voice_keys = [key.strip() for key in configured.split(",") if key.strip()]
    if not bearer_matches(request, voice_keys):
        raise HTTPException(
            status_code=401,
            detail="Unauthorized",
            headers={"WWW-Authenticate": "Bearer"},
        )


@router.post("/infer", response_model=VoiceInferResponse, dependencies=[Depends(_require_voice_auth)])
async def voice_infer(req: VoiceInferRequest):
    """
    Voice inference endpoint - Full pipeline integration.

    Pipeline:
    1. STT: Audio → Text
    2. Embedding: Text → Vector
    3. Vector Search: Vector → Intent candidates
    4. Template Render: Intent → Reply text
    5. TTS: Reply text → Audio

    Args:
        req: VoiceInferRequest with base64 audio

    Returns:
        VoiceInferResponse with transcript, candidates, reply text, and TTS audio
    """
    pipeline_start = time.time()
    step_timings = {}

    try:
        # Step 1: STT - Audio → Text
        step_start = time.time()
        logger.info("Pipeline step started", extra={
            "step": "1/5",
            "component": "stt",
            "audio_format": req.audio_format
        })

        audio_bytes = base64.b64decode(req.bytes)
        text = stt.transcribe(audio_bytes, fmt=req.audio_format)
        step_timings["stt_ms"] = round((time.time() - step_start) * 1000, 2)

        logger.info("STT completed", extra={
            "step": "1/5",
            "transcript_length": len(text),
            "duration_ms": step_timings["stt_ms"]
        })

        if not text or not text.strip():
            logger.warning("No speech detected in audio")
            raise HTTPException(
                status_code=400,
                detail="No speech detected in audio"
            )

        # Step 2: Embedding - Text → Vector
        step_start = time.time()
        logger.info("Pipeline step started", extra={
            "step": "2/5",
            "component": "embedding"
        })

        vec = embed.encode(text)
        step_timings["embedding_ms"] = round((time.time() - step_start) * 1000, 2)

        logger.info("Embedding completed", extra={
            "step": "2/5",
            "embedding_dim": vec.shape[0] if hasattr(vec, 'shape') else len(vec),
            "duration_ms": step_timings["embedding_ms"]
        })

        # Step 3: Vector Search - Vector → Intent candidates
        step_start = time.time()
        top_k = req.top_k if req.top_k else INTENT_TOPK

        logger.info("Pipeline step started", extra={
            "step": "3/5",
            "component": "vector_search",
            "top_k": top_k
        })

        hits = vdb.search(vec, top_k=top_k, text=text)
        step_timings["vector_search_ms"] = round((time.time() - step_start) * 1000, 2)

        logger.info("Vector search completed", extra={
            "step": "3/5",
            "candidates_found": len(hits),
            "duration_ms": step_timings["vector_search_ms"]
        })

        # Convert hits to Candidate format
        candidates = [
            Candidate(
                id=hit["id"],
                score=hit["score"],
                meta=hit.get("meta", {})
            )
            for hit in hits
        ]

        # Step 4: Fallback Handling - Intent → Reply text
        step_start = time.time()

        # Extract matched intent information
        matched_intent_id = candidates[0].id if candidates else None
        matched_confidence = candidates[0].score if candidates else 0.0
        matched_template = None

        logger.info("Pipeline step started", extra={
            "step": "4/5",
            "component": "fallback",
            "matched_intent_id": matched_intent_id,
            "matched_confidence": matched_confidence
        })


        if candidates and candidates[0].score >= INTENT_THRESH:
            matched_template = candidates[0].meta.get("reply_template", "")
            if matched_template:
                # Render template with current time variables
                matched_template = template_renderer.render(matched_template)

        # Use fallback handler to determine response
        fallback_result = fallback_handler.handle_fallback(
            user_text=text,
            matched_intent_id=matched_intent_id,
            matched_confidence=matched_confidence,
            matched_template=matched_template,
            conversation_history=None,  # TODO: Add conversation history support
            context=None
        )

        reply_text = fallback_result.response_text
        step_timings["fallback_ms"] = round((time.time() - step_start) * 1000, 2)

        logger.info("Fallback completed", extra={
            "step": "4/5",
            "source": fallback_result.source.value,
            "reply_length": len(reply_text),
            "duration_ms": step_timings["fallback_ms"]
        })

        if not reply_text:
            reply_text = "죄송합니다. 응답을 생성할 수 없습니다."
            logger.warning("Empty reply text, using default fallback")

        # Step 5: TTS - Reply text → Audio
        step_start = time.time()
        logger.info("Pipeline step started", extra={
            "step": "5/5",
            "component": "tts",
            "text_length": len(reply_text)
        })

        audio_output = tts.speak(reply_text)
        audio_b64 = base64.b64encode(audio_output).decode()
        step_timings["tts_ms"] = round((time.time() - step_start) * 1000, 2)

        logger.info("TTS completed", extra={
            "step": "5/5",
            "audio_size_bytes": len(audio_output),
            "duration_ms": step_timings["tts_ms"]
        })

        # Build response
        response = VoiceInferResponse(
            final_transcript=text,
            candidates=candidates,
            final_reply_text=reply_text,
            tts_audio_b64=audio_b64,
            fallback_source=fallback_result.source.value,
            fallback_metadata=fallback_result.metadata
        )

        # Log pipeline completion with comprehensive metrics
        total_duration_ms = round((time.time() - pipeline_start) * 1000, 2)
        step_timings["total_ms"] = total_duration_ms

        logger.info("Pipeline completed successfully", extra={
            "candidates_count": len(candidates),
            "fallback_source": fallback_result.source.value,
            "matched_confidence": matched_confidence,
            "timings": step_timings,
            "total_duration_ms": total_duration_ms
        })

        return response

    except HTTPException as e:
        logger.warning("HTTP exception in pipeline", extra={
            "status_code": e.status_code,
            "detail": e.detail
        })
        raise
    except Exception as e:
        logger.error("Pipeline failed with exception", extra={
            "error_type": type(e).__name__
        })
        raise HTTPException(
            status_code=500,
            detail="Voice inference failed"
        )
