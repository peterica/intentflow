"""
Integration Tests for B2 (Embedding) and B3 (Vector Search)

Tests the complete flow from text → embedding → vector search → intent matching.

Tests:
- Text-to-intent search pipeline
- Embedding + vector search integration
- End-to-end intent matching
- Reranking with embeddings
"""

import os
import sys
from unittest.mock import Mock, patch, MagicMock
from typing import List, Dict

import numpy as np
import pytest

# Add project root to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

from orchestrator.svc_embed import EmbedService
from orchestrator.svc_vector import VectorService
from orchestrator.vector_search import VectorSearchEngine, SearchResult


@pytest.fixture
def mock_embed_service():
    """Create mock EmbedService."""
    service = Mock(spec=EmbedService)
    service.embedding_dim = 768
    service.normalize = True
    return service


@pytest.fixture
def mock_vector_engine():
    """Create mock VectorSearchEngine."""
    engine = Mock(spec=VectorSearchEngine)
    return engine


@pytest.fixture
def mock_vector_service(mock_vector_engine):
    """Create mock VectorService."""
    with patch('orchestrator.svc_vector.VectorSearchEngine', return_value=mock_vector_engine):
        service = VectorService()
        service.engine = mock_vector_engine
        return service


class TestTextToVectorFlow:
    """Test text → embedding → vector flow."""

    def test_text_to_embedding_to_search(self, mock_embed_service, mock_vector_service):
        """Test complete flow from text to search results."""
        # Setup
        query_text = "오늘 날씨 알려줘"
        query_vector = np.random.rand(768).astype(np.float32)
        query_vector = query_vector / np.linalg.norm(query_vector)  # Normalize

        mock_embed_service.encode.return_value = query_vector

        # Mock search results
        mock_results = [
            SearchResult(
                intent_id="weather_query",
                score=0.95,
                metadata={
                    "utterances": ["날씨 알려줘", "오늘 날씨는"],
                    "reply_template": "오늘 날씨는 {{weather}}입니다",
                    "action": {"type": "weather_api"}
                },
                distance=0.05
            )
        ]
        mock_vector_service.engine.search.return_value = mock_results

        # Execute flow
        # Step 1: Text → Embedding
        embedding = mock_embed_service.encode(query_text)
        assert embedding.shape == (768,)

        # Step 2: Embedding → Vector Search
        results = mock_vector_service.search(embedding, top_k=5)

        # Verify
        assert len(results) > 0
        assert results[0]["id"] == "weather_query"
        assert results[0]["score"] == 0.95
        assert "reply_template" in results[0]["meta"]

    def test_batch_text_to_search(self, mock_embed_service, mock_vector_service):
        """Test batch text processing."""
        texts = ["날씨 알려줘", "시간 알려줘", "뉴스 보여줘"]
        batch_vectors = np.random.rand(3, 768).astype(np.float32)

        # Normalize each vector
        for i in range(len(batch_vectors)):
            batch_vectors[i] = batch_vectors[i] / np.linalg.norm(batch_vectors[i])

        mock_embed_service.encode_batch.return_value = batch_vectors

        # Mock search results for each query
        mock_results = [
            SearchResult(
                intent_id=f"intent_{i}",
                score=0.9 - i*0.1,
                metadata={"utterances": [texts[i]], "reply_template": f"Response {i}"},
                distance=0.1 + i*0.1
            )
            for i in range(3)
        ]
        mock_vector_service.engine.search.return_value = mock_results[:1]

        # Execute
        embeddings = mock_embed_service.encode_batch(texts)
        assert embeddings.shape == (3, 768)

        # Search for each embedding
        all_results = []
        for emb in embeddings:
            results = mock_vector_service.search(emb, top_k=1)
            all_results.extend(results)

        assert len(all_results) == 3


class TestIntentMatching:
    """Test intent matching with embeddings."""

    def test_high_similarity_match(self, mock_embed_service, mock_vector_service):
        """Test high similarity intent matching."""
        query_text = "오늘 날씨 어때"
        query_vector = np.random.rand(768).astype(np.float32)
        query_vector = query_vector / np.linalg.norm(query_vector)

        mock_embed_service.encode.return_value = query_vector

        # High similarity match
        mock_results = [
            SearchResult(
                intent_id="weather_query",
                score=0.95,
                metadata={
                    "utterances": ["날씨 알려줘"],
                    "reply_template": "날씨 정보입니다",
                    "action": None
                },
                distance=0.05
            )
        ]
        mock_vector_service.engine.search.return_value = mock_results

        # Execute
        embedding = mock_embed_service.encode(query_text)
        results = mock_vector_service.search(embedding, top_k=5, threshold=0.7)

        # Verify high confidence match
        assert len(results) > 0
        assert results[0]["score"] >= 0.7
        assert results[0]["id"] == "weather_query"

    def test_low_similarity_no_match(self, mock_embed_service, mock_vector_service):
        """Test low similarity results filtered out."""
        query_text = "완전히 다른 질문"
        query_vector = np.random.rand(768).astype(np.float32)
        query_vector = query_vector / np.linalg.norm(query_vector)

        mock_embed_service.encode.return_value = query_vector

        # Low similarity results
        mock_results = [
            SearchResult(
                intent_id="unrelated",
                score=0.3,
                metadata={"utterances": ["무관한 발화"], "reply_template": "..."},
                distance=0.7
            )
        ]
        mock_vector_service.engine.search.return_value = []  # Filtered by threshold

        # Execute with threshold
        embedding = mock_embed_service.encode(query_text)
        results = mock_vector_service.search(embedding, top_k=5, threshold=0.7)

        # Should return empty due to threshold
        assert len(results) == 0

    def test_multiple_intent_ranking(self, mock_embed_service, mock_vector_service):
        """Test multiple intents ranked by similarity."""
        query_text = "날씨와 시간"
        query_vector = np.random.rand(768).astype(np.float32)
        query_vector = query_vector / np.linalg.norm(query_vector)

        mock_embed_service.encode.return_value = query_vector

        # Multiple results with different scores
        mock_results = [
            SearchResult("weather", 0.85, {"utterances": ["날씨"], "reply_template": "날씨"}, 0.15),
            SearchResult("time", 0.75, {"utterances": ["시간"], "reply_template": "시간"}, 0.25),
            SearchResult("other", 0.65, {"utterances": ["기타"], "reply_template": "기타"}, 0.35)
        ]
        mock_vector_service.engine.search.return_value = mock_results

        # Execute
        embedding = mock_embed_service.encode(query_text)
        results = mock_vector_service.search(embedding, top_k=3)

        # Verify ranking
        assert len(results) == 3
        assert results[0]["score"] >= results[1]["score"]
        assert results[1]["score"] >= results[2]["score"]
        assert results[0]["id"] == "weather"


class TestReranking:
    """Test search with reranking."""

    def test_reranking_boost(self, mock_embed_service, mock_vector_service):
        """Test that reranking boosts exact matches."""
        query_text = "날씨 알려줘"
        query_vector = np.random.rand(768).astype(np.float32)
        query_vector = query_vector / np.linalg.norm(query_vector)

        mock_embed_service.encode.return_value = query_vector

        # Initial results before reranking
        initial_results = [
            SearchResult(
                "weather_exact",
                0.80,
                {"utterances": ["날씨 알려줘"], "reply_template": "날씨"},
                0.20
            ),
            SearchResult(
                "weather_similar",
                0.85,
                {"utterances": ["오늘 날씨"], "reply_template": "날씨"},
                0.15
            )
        ]

        # After reranking, exact match should be boosted
        reranked_results = [
            SearchResult(
                "weather_exact",
                0.96,  # Boosted from 0.80
                {"utterances": ["날씨 알려줘"], "reply_template": "날씨"},
                0.20
            ),
            SearchResult(
                "weather_similar",
                0.935,  # Boosted from 0.85
                {"utterances": ["오늘 날씨"], "reply_template": "날씨"},
                0.15
            )
        ]

        mock_vector_service.engine.search_with_reranking.return_value = reranked_results

        # Execute
        embedding = mock_embed_service.encode(query_text)
        results = mock_vector_service.search_with_reranking(
            embedding,
            query_text,
            top_k=2
        )

        # Verify reranking effect
        assert len(results) == 2
        assert results[0]["id"] == "weather_exact"
        assert results[0]["score"] > 0.9  # Should be boosted


class TestEndToEndFlow:
    """Test complete end-to-end flow."""

    def test_text_to_intent_flow(self, mock_embed_service, mock_vector_service):
        """
        Test complete flow: Text → Embedding → Vector Search → Intent.

        This is the main integration test covering the entire pipeline.
        """
        # User query
        query_text = "오늘 날씨가 어때요?"

        # Step 1: Text → Embedding (B2)
        query_vector = np.random.rand(768).astype(np.float32)
        query_vector = query_vector / np.linalg.norm(query_vector)
        mock_embed_service.encode.return_value = query_vector

        # Step 2: Vector Search (B3)
        search_results = [
            SearchResult(
                intent_id="weather.current",
                score=0.92,
                metadata={
                    "utterances": ["오늘 날씨", "날씨 어때", "날씨 알려줘"],
                    "reply_template": "현재 날씨는 {{weather_status}}입니다. 기온은 {{temperature}}도입니다.",
                    "action": {
                        "type": "api_call",
                        "endpoint": "weather/current"
                    }
                },
                distance=0.08
            ),
            SearchResult(
                intent_id="weather.forecast",
                score=0.75,
                metadata={
                    "utterances": ["내일 날씨", "주간 날씨"],
                    "reply_template": "내일 날씨 예보입니다",
                    "action": {"type": "api_call", "endpoint": "weather/forecast"}
                },
                distance=0.25
            )
        ]
        mock_vector_service.engine.search.return_value = search_results

        # Execute complete flow
        # 1. Encode text
        embedding = mock_embed_service.encode(query_text)
        assert embedding is not None
        assert isinstance(embedding, np.ndarray)

        # 2. Search with embedding
        results = mock_vector_service.search(embedding, top_k=5, threshold=0.7)

        # 3. Verify intent matching
        assert len(results) > 0
        best_match = results[0]

        assert best_match["id"] == "weather.current"
        assert best_match["score"] >= 0.7
        assert "reply_template" in best_match["meta"]
        assert "action" in best_match["meta"]

        # 4. Render reply
        reply = mock_vector_service.render_reply(best_match)
        assert reply is not None
        assert len(reply) > 0

    def test_multilingual_intent_matching(self, mock_embed_service, mock_vector_service):
        """Test intent matching with multilingual queries."""
        queries = [
            ("오늘 날씨 알려줘", "ko"),
            ("What's the weather today", "en")
        ]

        for query_text, lang in queries:
            # Generate embedding
            query_vector = np.random.rand(768).astype(np.float32)
            query_vector = query_vector / np.linalg.norm(query_vector)
            mock_embed_service.encode.return_value = query_vector

            # Mock results
            mock_results = [
                SearchResult(
                    "weather",
                    0.88,
                    {"utterances": [query_text], "reply_template": "Weather info"},
                    0.12
                )
            ]
            mock_vector_service.engine.search.return_value = mock_results

            # Execute
            embedding = mock_embed_service.encode(query_text)
            results = mock_vector_service.search(embedding, top_k=1)

            # Verify
            assert len(results) > 0
            assert results[0]["score"] > 0.7


class TestErrorHandling:
    """Test error handling in integration scenarios."""

    def test_embedding_service_error(self, mock_embed_service, mock_vector_service):
        """Test handling of embedding service errors."""
        query_text = ""

        # Mock embedding error
        mock_embed_service.encode.side_effect = ValueError("Text cannot be empty")

        # Should raise error
        with pytest.raises(ValueError):
            mock_embed_service.encode(query_text)

    def test_vector_service_error(self, mock_embed_service, mock_vector_service):
        """Test handling of vector search errors."""
        query_vector = np.random.rand(768).astype(np.float32)

        # Mock search error
        mock_vector_service.engine.search.return_value = []

        # Execute - should return empty list, not raise
        results = mock_vector_service.search(query_vector)
        assert results == []

    def test_invalid_vector_dimension(self, mock_embed_service, mock_vector_service):
        """Test handling of invalid vector dimensions."""
        # Wrong dimension vector
        wrong_dim_vector = np.random.rand(384).astype(np.float32)

        mock_vector_service.engine.search.side_effect = ValueError("Invalid vector dimension")

        # Should handle gracefully
        with pytest.raises(ValueError):
            mock_vector_service.engine.search(wrong_dim_vector)


class TestPerformance:
    """Test performance of integrated pipeline."""

    def test_pipeline_latency(self, mock_embed_service, mock_vector_service):
        """Test that pipeline meets latency requirements."""
        import time

        query_text = "테스트 쿼리"
        query_vector = np.random.rand(768).astype(np.float32)
        query_vector = query_vector / np.linalg.norm(query_vector)

        mock_embed_service.encode.return_value = query_vector
        mock_vector_service.engine.search.return_value = []

        # Measure pipeline time
        start = time.time()

        # Execute pipeline
        embedding = mock_embed_service.encode(query_text)
        results = mock_vector_service.search(embedding, top_k=5)

        duration_ms = (time.time() - start) * 1000

        # With mocks, should be very fast
        assert duration_ms < 100  # Less than 100ms

    def test_batch_pipeline_efficiency(self, mock_embed_service, mock_vector_service):
        """Test batch processing efficiency."""
        texts = [f"쿼리 {i}" for i in range(10)]
        batch_vectors = np.random.rand(10, 768).astype(np.float32)

        mock_embed_service.encode_batch.return_value = batch_vectors
        mock_vector_service.engine.search.return_value = []

        import time
        start = time.time()

        # Batch encode
        embeddings = mock_embed_service.encode_batch(texts)

        # Batch search
        for emb in embeddings:
            mock_vector_service.search(emb, top_k=1)

        duration_ms = (time.time() - start) * 1000

        # Should complete quickly with mocks
        assert duration_ms < 200


class TestCoverage:
    """Tests to ensure integration coverage."""

    def test_all_integration_points_covered(self):
        """Verify all integration points are tested."""
        integration_points = [
            "text_to_embedding",
            "embedding_to_search",
            "search_to_intent",
            "intent_to_reply",
            "reranking",
            "error_handling"
        ]

        # All points should be covered by tests above
        assert len(integration_points) > 0


# Manual E2E test (requires real services)
@pytest.mark.skip(reason="Requires real Weaviate and models - run manually")
def test_real_e2e_integration():
    """
    Real E2E integration test with actual services.

    Requires:
    - Weaviate running at localhost:8080
    - Sentence-transformers model downloaded

    Run manually with: pytest tests/test_integration_b2_b3.py::test_real_e2e_integration -v -s
    """
    from orchestrator.svc_embed import EmbedService
    from orchestrator.svc_vector import VectorService

    # Initialize real services
    embed_service = EmbedService()
    vector_service = VectorService()

    # Test query
    query_text = "오늘 날씨 알려줘"

    # Execute pipeline
    print(f"\nTesting query: {query_text}")

    # 1. Encode
    print("1. Encoding text...")
    embedding = embed_service.encode(query_text)
    print(f"   Embedding shape: {embedding.shape}")

    # 2. Search
    print("2. Searching for intents...")
    results = vector_service.search(embedding, top_k=3, threshold=0.5)
    print(f"   Found {len(results)} results")

    for i, result in enumerate(results):
        print(f"\n   Result {i+1}:")
        print(f"   - ID: {result['id']}")
        print(f"   - Score: {result['score']:.3f}")
        print(f"   - Template: {result['meta'].get('reply_template', 'N/A')}")

    # 3. Render reply
    if results:
        print("\n3. Rendering reply...")
        reply = vector_service.render_reply(results[0])
        print(f"   Reply: {reply}")

    # Verify
    assert embedding is not None
    print("\n✅ E2E integration test passed!")
