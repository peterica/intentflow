"""
Vector Search Module for IntentFlow

Handles vector similarity search using Weaviate for intent matching.
Implements cosine similarity-based nearest neighbor search with configurable
thresholds and top-k filtering.
"""

import json
import weaviate
import numpy as np
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)


def stored_class_name(name: str) -> str:
    """
    Return the name Weaviate stores and reports for a collection.

    The server upper-cases the first letter ("intents" -> "Intents") and the
    client does the same for requests, but responses carry the stored name.
    """
    return name[:1].upper() + name[1:]


def decode_action(action):
    """Restore an action that IntentLoader stored as JSON text."""
    if not isinstance(action, str):
        return action
    try:
        return json.loads(action)
    except ValueError:
        logger.warning(f"Ignoring action that is not valid JSON: {action!r}")
        return None


def normalize_utterance(text: str) -> str:
    """The form in which an utterance is compared with the registered ones.

    STT ends sentences with punctuation, which the examples in the intent files lack.
    """
    return " ".join(text.split()).strip(" .,!?~").lower()


@dataclass
class SearchResult:
    """Represents a single search result from vector database"""
    intent_id: str
    score: float
    metadata: Dict
    distance: float


class VectorSearchEngine:
    """
    Vector search engine using Weaviate for intent matching.

    Performs cosine similarity search to find the most relevant intents
    based on query vector embeddings.
    """

    def __init__(self, host: str, port: int, collection: str):
        """
        Initialize vector search engine.

        Args:
            host: Weaviate host URL (e.g., "http://weaviate")
            port: Weaviate port
            collection: Collection/class name to search in
        """
        self.host = host
        self.port = port
        self.collection = collection
        self.client: Optional[weaviate.Client] = None
        self._connect()

    def _connect(self) -> None:
        """Establish connection to Weaviate instance"""
        try:
            url = f"{self.host}:{self.port}"
            self.client = weaviate.Client(url=url)

            # Verify connection
            if not self.client.is_ready():
                raise ConnectionError(f"Weaviate not ready at {url}")

            logger.info(f"Connected to Weaviate at {url}")
        except Exception as e:
            logger.error(f"Failed to connect to Weaviate: {e}")
            raise

    def search(
        self,
        query_vector: np.ndarray,
        top_k: int = 5,
        threshold: float = 0.0,
        filters: Optional[Dict] = None,
        query_text: Optional[str] = None
    ) -> List[SearchResult]:
        """
        Perform vector similarity search.

        An intent is stored as the mean vector of its utterances, so a short utterance can
        be nearer to another intent than to its own. With `query_text`, the intent that has
        this very utterance registered comes first, with score 1.0
        (docs/PHASE16_INTENT_MATCHING.md).

        Args:
            query_vector: Query embedding vector (numpy array)
            top_k: Maximum number of results to return
            threshold: Minimum similarity score threshold (0.0 to 1.0)
            filters: Optional metadata filters
            query_text: The utterance that query_vector encodes

        Returns:
            List of SearchResult objects sorted by score (descending)

        Raises:
            ValueError: If query_vector is invalid
            RuntimeError: If search fails
        """
        if self.client is None:
            raise RuntimeError("Not connected to Weaviate")

        # Validate input
        if not isinstance(query_vector, np.ndarray):
            raise ValueError("query_vector must be numpy array")

        if query_vector.ndim != 1:
            raise ValueError("query_vector must be 1-dimensional")

        if not (0.0 <= threshold <= 1.0):
            raise ValueError(f"threshold must be in [0.0, 1.0], got {threshold}")

        # Normalize vector for cosine similarity
        query_vector = query_vector / (np.linalg.norm(query_vector) + 1e-8)

        try:
            # Build Weaviate query
            query = (
                self.client.query
                .get(self.collection, ["intent_id", "utterances", "reply_template", "action"])
                .with_near_vector({"vector": query_vector.tolist()})
                .with_limit(top_k * 2)  # Get more to filter by threshold
                .with_additional(["distance", "certainty"])
            )

            # Add filters if provided
            if filters:
                query = query.with_where(filters)

            # Execute query
            response = query.do()

            # Parse results
            results = []
            for item in self._items(response):
                # Extract score (certainty = 1 - distance/2 for cosine)
                distance = item.get("_additional", {}).get("distance", 1.0)
                certainty = item.get("_additional", {}).get("certainty", 0.0)

                # Apply threshold filter
                if certainty >= threshold:
                    results.append(self._to_result(item, certainty, distance))

            if query_text is not None:
                registered = self._find_registered(query_text, filters)
                if registered:
                    results = [r for r in results if r.intent_id != registered.intent_id]
                    results.append(registered)

            # Sort by score descending and limit to top_k
            results.sort(key=lambda x: x.score, reverse=True)
            results = results[:top_k]

            logger.debug(f"Found {len(results)} results above threshold {threshold}")
            return results

        except Exception as e:
            logger.error(f"Vector search failed: {e}")
            raise RuntimeError(f"Search failed: {e}")

    def _items(self, response: Dict) -> List[Dict]:
        """The objects of this collection in a Get response.

        Weaviate answers a failed query with null instead of a list. Reading that raises,
        so that an error does not look like "no match".
        """
        by_class = {
            stored_class_name(name): objects
            for name, objects in response.get("data", {}).get("Get", {}).items()
        }
        return by_class.get(stored_class_name(self.collection), [])

    @staticmethod
    def _to_result(item: Dict, score: float, distance: float) -> SearchResult:
        return SearchResult(
            intent_id=item.get("intent_id", "unknown"),
            score=float(score),
            metadata={
                "utterances": item.get("utterances", []),
                "reply_template": item.get("reply_template", ""),
                "action": decode_action(item.get("action"))
            },
            distance=float(distance)
        )

    def _find_registered(
        self, query_text: str, filters: Optional[Dict]
    ) -> Optional[SearchResult]:
        """The intent that has this utterance registered, however far its mean vector is."""
        wanted = normalize_utterance(query_text)
        if not wanted:
            return None
        # Weaviate compares words, not the whole text, so this only narrows the candidates.
        where = {"path": ["utterances"], "operator": "Equal", "valueText": wanted}
        if filters:
            where = {"operator": "And", "operands": [where, filters]}
        response = (
            self.client.query
            .get(self.collection, ["intent_id", "utterances", "reply_template", "action"])
            .with_where(where)
            .with_limit(100)
            .do()
        )
        for item in self._items(response):
            if wanted in map(normalize_utterance, item.get("utterances") or []):
                return self._to_result(item, 1.0, 0.0)
        return None

    def search_with_reranking(
        self,
        query_vector: np.ndarray,
        query_text: str,
        top_k: int = 5,
        threshold: float = 0.0
    ) -> List[SearchResult]:
        """
        Search with optional text-based reranking.

        First performs vector search, then optionally reranks results
        based on text similarity for improved accuracy.

        Args:
            query_vector: Query embedding vector
            query_text: Original query text for reranking
            top_k: Maximum number of results
            threshold: Minimum score threshold

        Returns:
            Reranked list of SearchResult objects
        """
        # Get initial results with higher limit for reranking
        initial_results = self.search(
            query_vector=query_vector,
            top_k=top_k * 3,
            threshold=threshold * 0.8  # Lower threshold for recall
        )

        if not initial_results:
            return []

        # Simple lexical reranking based on exact/partial matches
        query_lower = query_text.lower()

        for result in initial_results:
            utterances = result.metadata.get("utterances", [])

            # Boost score if exact match found
            if any(query_lower == utt.lower() for utt in utterances):
                result.score = min(1.0, result.score * 1.2)
            # Moderate boost for partial match
            elif any(query_lower in utt.lower() or utt.lower() in query_lower
                    for utt in utterances):
                result.score = min(1.0, result.score * 1.1)

        # Re-sort and filter by final threshold
        initial_results.sort(key=lambda x: x.score, reverse=True)
        final_results = [r for r in initial_results if r.score >= threshold][:top_k]

        return final_results

    def health_check(self) -> Tuple[bool, str]:
        """
        Check if Weaviate connection is healthy.

        Returns:
            Tuple of (is_healthy, status_message)
        """
        try:
            if self.client is None:
                return False, "Client not initialized"

            if not self.client.is_ready():
                return False, "Weaviate not ready"

            # Try to get schema to verify collection exists
            schema = self.client.schema.get()
            classes = [stored_class_name(c["class"]) for c in schema.get("classes", [])]

            if stored_class_name(self.collection) not in classes:
                return False, f"Collection '{self.collection}' not found"

            return True, "OK"

        except Exception as e:
            return False, f"Health check failed: {e}"

    def close(self) -> None:
        """Close connection to Weaviate"""
        if self.client:
            # Weaviate client doesn't have explicit close
            self.client = None
            logger.info("Closed Weaviate connection")
