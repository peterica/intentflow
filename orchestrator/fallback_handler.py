"""
Fallback Handler for Intent Matching

Coordinates fallback logic when vector search confidence is below threshold.
Integrates with LLM service for contextual response generation.
"""

import os
import logging
from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from enum import Enum

from orchestrator.svc_llm import get_llm_service, LLMResponse, LLMProviderError

logger = logging.getLogger(__name__)


class FallbackSource(Enum):
    """Source of fallback response"""
    INTENT_MATCH = "intent"  # High confidence intent match
    LLM_FALLBACK = "llm"  # LLM-generated response
    DEFAULT_MESSAGE = "default"  # Default fallback message


@dataclass
class FallbackResult:
    """Result of fallback handling"""
    response_text: str
    source: FallbackSource
    confidence: float
    intent_id: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class FallbackHandler:
    """
    Handles fallback logic for intent matching.

    Decision flow:
    1. If confidence >= INTENT_THRESH: Use matched intent
    2. If FALLBACK_THRESH <= confidence < INTENT_THRESH: Use LLM fallback
    3. If confidence < FALLBACK_THRESH: Use default message

    Configuration via environment variables:
    - INTENT_THRESH: Confidence threshold for intent matching (default: 0.75)
    - FALLBACK_ENABLED: Enable LLM fallback (default: true)
    - FALLBACK_THRESH: Minimum confidence for LLM fallback (default: 0.50)
    - FALLBACK_MAX_HISTORY: Max conversation turns to include (default: 5)
    """

    def __init__(self):
        """Initialize fallback handler"""
        self.intent_thresh = float(os.getenv("INTENT_THRESH", "0.75"))
        self.fallback_enabled = os.getenv("FALLBACK_ENABLED", "true").lower() == "true"
        self.fallback_thresh = float(os.getenv("FALLBACK_THRESH", "0.50"))
        self.max_history = int(os.getenv("FALLBACK_MAX_HISTORY", "5"))

        # LLM service
        self.llm_service = get_llm_service() if self.fallback_enabled else None

        # Statistics
        self._stats = {
            "total_requests": 0,
            "intent_matches": 0,
            "llm_fallbacks": 0,
            "default_fallbacks": 0,
            "llm_errors": 0
        }

        logger.info(
            f"Fallback Handler initialized: "
            f"intent_thresh={self.intent_thresh}, "
            f"fallback_thresh={self.fallback_thresh}, "
            f"enabled={self.fallback_enabled}"
        )

    def handle_fallback(
        self,
        user_text: str,
        matched_intent_id: Optional[str],
        matched_confidence: float,
        matched_template: Optional[str] = None,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        context: Optional[Dict[str, Any]] = None
    ) -> FallbackResult:
        """
        Handle fallback logic based on confidence threshold.

        Args:
            user_text: User's query text
            matched_intent_id: ID of matched intent (if any)
            matched_confidence: Confidence score of match (0.0-1.0)
            matched_template: Template text of matched intent (if any)
            conversation_history: Optional conversation history
            context: Optional additional context

        Returns:
            FallbackResult with response text and metadata
        """
        self._stats["total_requests"] += 1

        logger.info(
            f"Fallback decision: confidence={matched_confidence:.3f}, "
            f"intent={matched_intent_id}, thresh={self.intent_thresh}"
        )

        # Decision 1: High confidence intent match
        if matched_confidence >= self.intent_thresh:
            if matched_template:
                self._stats["intent_matches"] += 1
                logger.info(f"Using matched intent: {matched_intent_id} (confidence={matched_confidence:.3f})")
                return FallbackResult(
                    response_text=matched_template,
                    source=FallbackSource.INTENT_MATCH,
                    confidence=matched_confidence,
                    intent_id=matched_intent_id,
                    metadata={"reason": "high_confidence"}
                )
            else:
                logger.warning(f"Intent {matched_intent_id} matched but no template available")
                # Fall through to LLM fallback

        # Decision 2: LLM fallback for moderate confidence
        if self.fallback_enabled and matched_confidence >= self.fallback_thresh:
            try:
                # Prepare context with intent information
                llm_context = context or {}
                if matched_intent_id:
                    llm_context["matched_intent"] = matched_intent_id
                    llm_context["matched_confidence"] = matched_confidence

                # Truncate conversation history
                limited_history = None
                if conversation_history:
                    limited_history = conversation_history[-self.max_history:]

                # Call LLM service
                logger.info("Attempting LLM fallback", extra={"transcript_length": len(user_text)})
                llm_response = self.llm_service.generate_response(
                    user_text,
                    conversation_history=limited_history,
                    context=llm_context
                )

                self._stats["llm_fallbacks"] += 1
                logger.info(
                    f"LLM fallback successful: "
                    f"{llm_response.latency_ms:.0f}ms, "
                    f"{llm_response.tokens_used} tokens"
                )

                return FallbackResult(
                    response_text=llm_response.text,
                    source=FallbackSource.LLM_FALLBACK,
                    confidence=matched_confidence,
                    intent_id=matched_intent_id,
                    metadata={
                        "reason": "low_confidence" if matched_confidence < self.intent_thresh else "no_template",
                        "llm_model": llm_response.model,
                        "llm_provider": llm_response.provider,
                        "llm_tokens": llm_response.tokens_used,
                        "llm_latency_ms": llm_response.latency_ms,
                        "llm_cached": llm_response.cached
                    }
                )

            except LLMProviderError as e:
                logger.error("LLM fallback failed: %s", type(e).__name__)
                self._stats["llm_errors"] += 1
                # Fall through to default message

        # Decision 3: Default fallback message
        self._stats["default_fallbacks"] += 1
        logger.info(
            f"Using default fallback: "
            f"confidence={matched_confidence:.3f} < thresh={self.fallback_thresh}"
        )

        return FallbackResult(
            response_text=self._get_default_message(matched_confidence),
            source=FallbackSource.DEFAULT_MESSAGE,
            confidence=matched_confidence,
            intent_id=matched_intent_id,
            metadata={
                "reason": "very_low_confidence" if matched_confidence < self.fallback_thresh else "llm_disabled"
            }
        )

    def _get_default_message(self, confidence: float) -> str:
        """Get default fallback message based on confidence"""
        if confidence >= 0.40:
            return "죄송합니다. 정확히 이해하지 못했습니다. 다시 한 번 말씀해주시겠어요?"
        else:
            return "죄송합니다. 요청을 이해할 수 없습니다. 다른 방식으로 질문해주세요."

    def get_stats(self) -> Dict[str, Any]:
        """Get fallback statistics"""
        total = self._stats["total_requests"]
        if total == 0:
            return {**self._stats, "fallback_rate": 0.0, "llm_success_rate": 0.0}

        fallback_rate = (self._stats["llm_fallbacks"] + self._stats["default_fallbacks"]) / total
        llm_attempts = self._stats["llm_fallbacks"] + self._stats["llm_errors"]
        llm_success_rate = self._stats["llm_fallbacks"] / llm_attempts if llm_attempts > 0 else 0.0

        return {
            **self._stats,
            "fallback_rate": fallback_rate,
            "llm_success_rate": llm_success_rate,
            "intent_match_rate": self._stats["intent_matches"] / total
        }

    def reset_stats(self):
        """Reset statistics"""
        for key in self._stats:
            self._stats[key] = 0
        logger.info("Fallback statistics reset")


# Global handler instance
_fallback_handler: Optional[FallbackHandler] = None


def get_fallback_handler() -> FallbackHandler:
    """Get or create global fallback handler instance"""
    global _fallback_handler
    if _fallback_handler is None:
        _fallback_handler = FallbackHandler()
    return _fallback_handler
