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

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
import base64
import os
import logging
from typing import List, Dict

from schema import VoiceInferRequest, VoiceInferResponse, Candidate
from svc_stt import STTService
from svc_embed import EmbedService
from svc_vector import VectorService
from svc_tts import TTSService
from template_renderer import TemplateRenderer
from fallback_handler import get_fallback_handler

logger = logging.getLogger(__name__)

router = APIRouter()

# Initialize services
try:
    stt = STTService()
    embed = EmbedService()
    vdb = VectorService()
    tts = TTSService()
    template_renderer = TemplateRenderer()
    fallback_handler = get_fallback_handler()
    logger.info("All services initialized successfully")
except Exception as e:
    logger.error(f"Service initialization failed: {e}")
    raise

# Configuration
INTENT_THRESH = float(os.getenv("INTENT_THRESH", "0.75"))
INTENT_TOPK = int(os.getenv("INTENT_TOPK", "5"))

logger.info(f"Voice Router configured: threshold={INTENT_THRESH}, topk={INTENT_TOPK}")


@router.post("/infer", response_model=VoiceInferResponse)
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
    try:
        # Step 1: STT - Audio → Text
        logger.info("Step 1/5: STT processing")
        audio_bytes = base64.b64decode(req.bytes)
        text = stt.transcribe(audio_bytes, fmt=req.audio_format)
        logger.info(f"STT result: '{text}'")

        if not text or not text.strip():
            raise HTTPException(
                status_code=400,
                detail="No speech detected in audio"
            )

        # Step 2: Embedding - Text → Vector
        logger.info("Step 2/5: Embedding generation")
        vec = embed.encode(text)
        logger.debug(f"Embedding shape: {vec.shape}")

        # Step 3: Vector Search - Vector → Intent candidates
        logger.info("Step 3/5: Vector search")
        top_k = req.top_k if req.top_k else INTENT_TOPK
        hits = vdb.search(vec, top_k=top_k)
        logger.info(f"Vector search returned {len(hits)} candidates")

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
        logger.info("Step 4/5: Fallback handling")

        # Extract matched intent information
        matched_intent_id = candidates[0].id if candidates else None
        matched_confidence = candidates[0].score if candidates else 0.0
        matched_template = None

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
        logger.info(f"Fallback decision: source={fallback_result.source.value}, text='{reply_text[:50]}...'")

        if not reply_text:
            reply_text = "죄송합니다. 응답을 생성할 수 없습니다."

        # Step 5: TTS - Reply text → Audio
        logger.info("Step 5/5: TTS synthesis")
        audio_output = tts.speak(reply_text)
        audio_b64 = base64.b64encode(audio_output).decode()
        logger.info(f"TTS output size: {len(audio_output)} bytes")

        # Build response
        response = VoiceInferResponse(
            final_transcript=text,
            candidates=candidates,
            final_reply_text=reply_text,
            tts_audio_b64=audio_b64,
            fallback_source=fallback_result.source.value,
            fallback_metadata=fallback_result.metadata
        )

        logger.info(
            f"Pipeline completed: {len(candidates)} candidates, "
            f"source={fallback_result.source.value}, "
            f"confidence={matched_confidence:.3f}"
        )
        return response

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Voice inference pipeline failed: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Voice inference failed: {str(e)}"
        )
