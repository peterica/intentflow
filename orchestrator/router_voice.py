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
from svc_llm import LLMService
from svc_tts import TTSService
from template_renderer import TemplateRenderer

logger = logging.getLogger(__name__)

router = APIRouter()

# Initialize services
try:
    stt = STTService()
    embed = EmbedService()
    vdb = VectorService()
    llm = LLMService()
    tts = TTSService()
    template_renderer = TemplateRenderer()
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

        # Step 4: Template Render - Intent → Reply text
        logger.info("Step 4/5: Template rendering")
        reply_text = ""

        if candidates and candidates[0].score >= INTENT_THRESH:
            # High confidence match - use template
            top_hit = candidates[0]
            template = top_hit.meta.get("reply_template", "")

            if template:
                # Render template with current time variables
                reply_text = template_renderer.render(template)
                logger.info(f"Template rendered: '{reply_text[:50]}...'")
            else:
                # Fallback to LLM if no template
                logger.warning(f"No template for intent {top_hit.id}, using LLM fallback")
                reply_text = llm.backoff(text)
        else:
            # Low confidence - use LLM fallback
            logger.info("Low confidence match, using LLM fallback")
            reply_text = llm.backoff(text)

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
            tts_audio_b64=audio_b64
        )

        logger.info(f"Pipeline completed successfully: {len(candidates)} candidates, threshold={INTENT_THRESH}")
        return response

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Voice inference pipeline failed: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Voice inference failed: {str(e)}"
        )
