"""
Vector Service for IntentFlow

Wrapper around VectorSearchEngine providing high-level intent matching
and template rendering functionality.
"""

import os
import numpy as np
from typing import List, Dict, Optional
import logging
from orchestrator.vector_search import VectorSearchEngine
from orchestrator.config import get_config

logger = logging.getLogger(__name__)


class VectorService:
    """
    High-level vector service for intent matching.

    Integrates vector search with template rendering and intent matching logic.
    """

    def __init__(self):
        """Initialize vector service with configuration"""
        config = get_config()

        self.host = config.vdb.host
        self.port = config.vdb.port
        self.collection = config.vdb.collection
        self.default_topk = config.vdb.topk
        self.threshold = config.vdb.threshold

        # Initialize search engine
        self.engine = VectorSearchEngine(
            host=self.host,
            port=self.port,
            collection=self.collection
        )

        logger.info(
            f"VectorService initialized: {self.host}:{self.port}, "
            f"collection={self.collection}, threshold={self.threshold}"
        )

    def search(
        self,
        vec: np.ndarray,
        top_k: Optional[int] = None,
        threshold: Optional[float] = None,
        text: Optional[str] = None
    ) -> List[Dict]:
        """
        Search for matching intents using vector similarity.

        Args:
            vec: Query vector (numpy array)
            top_k: Number of results to return (default: from config)
            threshold: Minimum score threshold (default: from config)
            text: The utterance itself; a registered one always finds its own intent

        Returns:
            List of dicts with structure:
            {
                "id": str,           # Intent ID
                "score": float,      # Similarity score (0.0-1.0)
                "meta": {           # Intent metadata
                    "reply_template": str,
                    "utterances": List[str],
                    "action": Optional[Dict]
                }
            }
        """
        if top_k is None:
            top_k = self.default_topk

        if threshold is None:
            threshold = self.threshold

        try:
            # Perform vector search
            results = self.engine.search(
                query_vector=vec,
                top_k=top_k,
                threshold=threshold,
                query_text=text
            )

            # Convert to API format
            formatted_results = []
            for result in results:
                formatted_results.append({
                    "id": result.intent_id,
                    "score": result.score,
                    "meta": result.metadata
                })

            logger.debug(f"Search returned {len(formatted_results)} results")
            return formatted_results

        except Exception as e:
            logger.error(f"Vector search failed: {e}")
            # Return empty list on error to allow fallback handling
            return []

    def search_with_reranking(
        self,
        vec: np.ndarray,
        text: str,
        top_k: Optional[int] = None,
        threshold: Optional[float] = None
    ) -> List[Dict]:
        """
        Search with text-based reranking for improved accuracy.

        Args:
            vec: Query vector
            text: Original query text
            top_k: Number of results
            threshold: Minimum score threshold

        Returns:
            List of reranked results in same format as search()
        """
        if top_k is None:
            top_k = self.default_topk

        if threshold is None:
            threshold = self.threshold

        try:
            results = self.engine.search_with_reranking(
                query_vector=vec,
                query_text=text,
                top_k=top_k,
                threshold=threshold
            )

            formatted_results = []
            for result in results:
                formatted_results.append({
                    "id": result.intent_id,
                    "score": result.score,
                    "meta": result.metadata
                })

            return formatted_results

        except Exception as e:
            logger.error(f"Reranking search failed: {e}")
            return []

    def render_reply(self, hit: dict, text: str = "") -> str:
        """
        Render reply template with optional variable substitution.

        Args:
            hit: Search result dict containing metadata
            text: Original query text (for template variables)

        Returns:
            Rendered reply text
        """
        template = hit.get("meta", {}).get("reply_template", "")

        if not template:
            logger.warning(f"No reply template for intent {hit.get('id')}")
            return ""

        # Simple template variable substitution
        # For now, just return template as-is
        # TODO: Implement Jinja2 or similar template rendering
        # with variables like {{now_hm}}, {{query}}, etc.

        return template

    def health_check(self) -> tuple[bool, str]:
        """
        Check vector service health.

        Returns:
            Tuple of (is_healthy, status_message)
        """
        return self.engine.health_check()
