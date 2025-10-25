"""
Unit Tests for Vector Search Module

Tests the VectorSearchEngine and VectorService implementations.
"""

import pytest
import numpy as np
from unittest.mock import Mock, MagicMock, patch
from orchestrator.vector_search import VectorSearchEngine, SearchResult
from orchestrator.svc_vector import VectorService


class TestSearchResult:
    """Test SearchResult dataclass"""

    def test_search_result_creation(self):
        """Test creating a search result"""
        result = SearchResult(
            intent_id="greet",
            score=0.95,
            metadata={"reply_template": "Hello!"},
            distance=0.05
        )

        assert result.intent_id == "greet"
        assert result.score == 0.95
        assert result.metadata["reply_template"] == "Hello!"
        assert result.distance == 0.05


class TestVectorSearchEngine:
    """Test VectorSearchEngine class"""

    @pytest.fixture
    def mock_weaviate_client(self):
        """Create mock Weaviate client"""
        client = Mock()
        client.is_ready.return_value = True
        client.schema.get.return_value = {
            "classes": [{"class": "intents"}]
        }
        return client

    @pytest.fixture
    def engine(self, mock_weaviate_client):
        """Create VectorSearchEngine with mocked client"""
        with patch('orchestrator.vector_search.weaviate.Client',
                   return_value=mock_weaviate_client):
            engine = VectorSearchEngine(
                host="http://localhost",
                port=8080,
                collection="intents"
            )
            return engine

    def test_engine_initialization(self, engine):
        """Test engine initializes correctly"""
        assert engine.host == "http://localhost"
        assert engine.port == 8080
        assert engine.collection == "intents"
        assert engine.client is not None

    def test_connect_failure(self):
        """Test connection failure handling"""
        with patch('orchestrator.vector_search.weaviate.Client') as mock_client:
            mock_client.return_value.is_ready.return_value = False

            with pytest.raises(ConnectionError):
                VectorSearchEngine(
                    host="http://invalid",
                    port=8080,
                    collection="intents"
                )

    def test_search_basic(self, engine):
        """Test basic vector search"""
        # Mock query response
        mock_response = {
            "data": {
                "Get": {
                    "intents": [
                        {
                            "intent_id": "greet",
                            "utterances": ["hello", "hi"],
                            "reply_template": "Hello!",
                            "action": None,
                            "_additional": {
                                "distance": 0.1,
                                "certainty": 0.9
                            }
                        }
                    ]
                }
            }
        }

        # Setup mock chain
        mock_query = Mock()
        mock_query.do.return_value = mock_response
        mock_query.with_additional.return_value = mock_query
        mock_query.with_limit.return_value = mock_query
        mock_query.with_near_vector.return_value = mock_query

        engine.client.query.get.return_value = mock_query

        # Execute search
        query_vec = np.random.rand(384).astype(np.float32)
        results = engine.search(query_vec, top_k=5, threshold=0.5)

        # Verify results
        assert len(results) == 1
        assert results[0].intent_id == "greet"
        assert results[0].score == 0.9
        assert results[0].metadata["reply_template"] == "Hello!"

    def test_search_with_threshold_filtering(self, engine):
        """Test threshold filtering in search"""
        mock_response = {
            "data": {
                "Get": {
                    "intents": [
                        {
                            "intent_id": "intent1",
                            "utterances": ["test"],
                            "reply_template": "Response1",
                            "action": None,
                            "_additional": {
                                "distance": 0.1,
                                "certainty": 0.9
                            }
                        },
                        {
                            "intent_id": "intent2",
                            "utterances": ["test2"],
                            "reply_template": "Response2",
                            "action": None,
                            "_additional": {
                                "distance": 0.5,
                                "certainty": 0.5
                            }
                        }
                    ]
                }
            }
        }

        mock_query = Mock()
        mock_query.do.return_value = mock_response
        mock_query.with_additional.return_value = mock_query
        mock_query.with_limit.return_value = mock_query
        mock_query.with_near_vector.return_value = mock_query

        engine.client.query.get.return_value = mock_query

        # Search with high threshold
        query_vec = np.random.rand(384).astype(np.float32)
        results = engine.search(query_vec, top_k=5, threshold=0.7)

        # Only high-scoring result should pass
        assert len(results) == 1
        assert results[0].intent_id == "intent1"

    def test_search_invalid_vector(self, engine):
        """Test search with invalid vector"""
        # Test non-numpy array
        with pytest.raises(ValueError, match="must be numpy array"):
            engine.search([1, 2, 3], top_k=5)

        # Test wrong dimensions
        with pytest.raises(ValueError, match="must be 1-dimensional"):
            engine.search(np.array([[1, 2, 3]]), top_k=5)

    def test_search_invalid_threshold(self, engine):
        """Test search with invalid threshold"""
        query_vec = np.random.rand(384).astype(np.float32)

        with pytest.raises(ValueError, match="threshold must be"):
            engine.search(query_vec, threshold=-0.1)

        with pytest.raises(ValueError, match="threshold must be"):
            engine.search(query_vec, threshold=1.5)

    def test_search_with_reranking(self, engine):
        """Test search with text-based reranking"""
        mock_response = {
            "data": {
                "Get": {
                    "intents": [
                        {
                            "intent_id": "greet",
                            "utterances": ["hello", "hi", "안녕"],
                            "reply_template": "Hello!",
                            "action": None,
                            "_additional": {
                                "distance": 0.2,
                                "certainty": 0.8
                            }
                        }
                    ]
                }
            }
        }

        mock_query = Mock()
        mock_query.do.return_value = mock_response
        mock_query.with_additional.return_value = mock_query
        mock_query.with_limit.return_value = mock_query
        mock_query.with_near_vector.return_value = mock_query

        engine.client.query.get.return_value = mock_query

        query_vec = np.random.rand(384).astype(np.float32)
        results = engine.search_with_reranking(
            query_vec,
            query_text="안녕",
            top_k=5,
            threshold=0.5
        )

        # Should boost score due to exact match
        assert len(results) == 1
        assert results[0].score >= 0.8  # Boosted from reranking

    def test_health_check_success(self, engine):
        """Test successful health check"""
        is_healthy, message = engine.health_check()

        assert is_healthy is True
        assert message == "OK"

    def test_health_check_collection_not_found(self, engine):
        """Test health check with missing collection"""
        engine.client.schema.get.return_value = {
            "classes": [{"class": "other_collection"}]
        }

        is_healthy, message = engine.health_check()

        assert is_healthy is False
        assert "not found" in message

    def test_close(self, engine):
        """Test closing connection"""
        engine.close()
        assert engine.client is None


class TestVectorService:
    """Test VectorService class"""

    @pytest.fixture
    def mock_config(self):
        """Create mock configuration"""
        config = Mock()
        config.vdb.host = "http://localhost"
        config.vdb.port = 8080
        config.vdb.collection = "intents"
        config.vdb.topk = 5
        config.vdb.threshold = 0.85
        return config

    @pytest.fixture
    def service(self, mock_config):
        """Create VectorService with mocked dependencies"""
        with patch('orchestrator.svc_vector.get_config', return_value=mock_config):
            with patch('orchestrator.svc_vector.VectorSearchEngine'):
                service = VectorService()
                return service

    def test_service_initialization(self, service, mock_config):
        """Test service initializes with correct config"""
        assert service.host == mock_config.vdb.host
        assert service.port == mock_config.vdb.port
        assert service.collection == mock_config.vdb.collection
        assert service.default_topk == mock_config.vdb.topk
        assert service.threshold == mock_config.vdb.threshold

    def test_search_success(self, service):
        """Test successful search"""
        # Mock search engine results
        mock_results = [
            SearchResult(
                intent_id="greet",
                score=0.92,
                metadata={
                    "reply_template": "Hello!",
                    "utterances": ["hi", "hello"],
                    "action": None
                },
                distance=0.08
            )
        ]

        service.engine.search = Mock(return_value=mock_results)

        # Execute search
        query_vec = np.random.rand(384).astype(np.float32)
        results = service.search(query_vec)

        # Verify format
        assert len(results) == 1
        assert results[0]["id"] == "greet"
        assert results[0]["score"] == 0.92
        assert results[0]["meta"]["reply_template"] == "Hello!"

    def test_search_with_custom_params(self, service):
        """Test search with custom top_k and threshold"""
        service.engine.search = Mock(return_value=[])

        query_vec = np.random.rand(384).astype(np.float32)
        service.search(query_vec, top_k=10, threshold=0.9)

        # Verify custom params passed to engine
        service.engine.search.assert_called_once()
        call_kwargs = service.engine.search.call_args[1]
        assert call_kwargs['top_k'] == 10
        assert call_kwargs['threshold'] == 0.9

    def test_search_error_handling(self, service):
        """Test search handles errors gracefully"""
        service.engine.search = Mock(side_effect=Exception("Search failed"))

        query_vec = np.random.rand(384).astype(np.float32)
        results = service.search(query_vec)

        # Should return empty list on error
        assert results == []

    def test_render_reply_basic(self, service):
        """Test basic reply rendering"""
        hit = {
            "id": "greet",
            "meta": {
                "reply_template": "Hello, how can I help?"
            }
        }

        reply = service.render_reply(hit)
        assert reply == "Hello, how can I help?"

    def test_render_reply_missing_template(self, service):
        """Test rendering with missing template"""
        hit = {
            "id": "unknown",
            "meta": {}
        }

        reply = service.render_reply(hit)
        assert reply == ""

    def test_health_check(self, service):
        """Test health check delegation"""
        service.engine.health_check = Mock(return_value=(True, "OK"))

        is_healthy, message = service.health_check()

        assert is_healthy is True
        assert message == "OK"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
