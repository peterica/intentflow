"""
Integration Tests for B3: Vector Search

Tests the complete vector search pipeline including:
- Intent loading from YAML
- Vector indexing with embeddings
- Similarity search and ranking
- End-to-end flow validation
"""

import pytest
import numpy as np
import weaviate
from unittest.mock import Mock
from pathlib import Path
from orchestrator.vector_search import VectorSearchEngine
from orchestrator.intent_loader import IntentLoader
from orchestrator.svc_vector import VectorService
from orchestrator.svc_embed import EmbedService


# Test fixtures for integration testing
@pytest.fixture(scope="module")
def sample_intents():
    """Sample intent data for testing"""
    return [
        {
            "intent_id": "greet",
            "utterances": ["안녕", "안녕하세요", "hi", "hello"],
            "reply_template": "안녕하세요! 무엇을 도와드릴까요?",
            "action": None
        },
        {
            "intent_id": "ask_time",
            "utterances": ["지금 몇 시야", "현재 시간", "time now"],
            "reply_template": "현재 시간은 {{now_hm}} 입니다.",
            "action": {"name": "get_time", "params_schema": {}}
        },
        {
            "intent_id": "goodbye",
            "utterances": ["안녕히 가세요", "bye", "잘 가"],
            "reply_template": "안녕히 가세요! 좋은 하루 되세요!",
            "action": None
        }
    ]


@pytest.fixture
def mock_embedder():
    """Mock embedder for testing"""
    class MockEmbedder:
        def __init__(self):
            self.dim = 384

        def encode(self, text: str) -> np.ndarray:
            """Generate deterministic mock embeddings based on text"""
            # Simple hash-based embedding for consistency
            np.random.seed(hash(text) % (2**32))
            vec = np.random.rand(self.dim).astype(np.float32)
            return vec / (np.linalg.norm(vec) + 1e-8)

    return MockEmbedder()


class TestVectorSearchIntegration:
    """Integration tests for vector search pipeline"""

    @pytest.mark.integration
    @pytest.mark.skipif(
        not Path("/tmp/weaviate").exists(),
        reason="Weaviate not available for integration testing"
    )
    def test_full_pipeline_with_real_weaviate(
        self,
        sample_intents,
        mock_embedder
    ):
        """
        Test complete pipeline with real Weaviate instance.

        Requires Weaviate running at localhost:8080
        """
        # Connect to Weaviate
        client = weaviate.Client("http://localhost:8080")

        if not client.is_ready():
            pytest.skip("Weaviate not available")

        collection = "test_intents"

        try:
            # Setup: Create loader and schema
            loader = IntentLoader(client, collection)
            loader.create_schema(embedding_dim=384)

            # Index intents
            success, failed = loader.index_all(sample_intents, mock_embedder)
            assert success == len(sample_intents)
            assert failed == 0

            # Create search engine
            engine = VectorSearchEngine(
                host="http://localhost",
                port=8080,
                collection=collection
            )

            # Test search: Find "greet" intent
            query_vec = mock_embedder.encode("안녕하세요")
            results = engine.search(query_vec, top_k=3, threshold=0.5)

            # Verify results
            assert len(results) > 0
            assert results[0].intent_id == "greet"  # Best match
            assert results[0].score >= 0.5

            # Test threshold filtering
            high_threshold_results = engine.search(
                query_vec,
                top_k=5,
                threshold=0.9
            )
            assert len(high_threshold_results) <= len(results)

        finally:
            # Cleanup
            try:
                client.schema.delete_class(collection)
            except:
                pass

    def test_mock_pipeline_without_weaviate(
        self,
        sample_intents,
        mock_embedder
    ):
        """
        Test pipeline with mocked Weaviate for CI/CD.

        This test runs without requiring actual Weaviate instance.
        """
        from unittest.mock import Mock, patch

        # Mock Weaviate client
        mock_client = Mock()
        mock_client.is_ready.return_value = True
        mock_client.schema.get.return_value = {
            "classes": [{"class": "intents"}]
        }

        # Mock search response
        def mock_search_response(query_vec, top_k):
            # Return results based on similarity to "greet" intent
            greet_vec = mock_embedder.encode("안녕하세요")
            similarity = np.dot(query_vec, greet_vec)

            mock_response = {
                "data": {
                    "Get": {
                        "intents": [
                            {
                                "intent_id": "greet",
                                "utterances": ["안녕", "안녕하세요"],
                                "reply_template": "안녕하세요!",
                                "action": None,
                                "_additional": {
                                    "distance": 1.0 - similarity,
                                    "certainty": similarity
                                }
                            }
                        ]
                    }
                }
            }
            return mock_response

        # Setup mock query chain
        mock_query = Mock()
        mock_client.query.get.return_value = mock_query
        mock_query.with_near_vector.return_value = mock_query
        mock_query.with_limit.return_value = mock_query
        mock_query.with_additional.return_value = mock_query

        # Patch and test
        with patch('orchestrator.vector_search.weaviate.Client',
                   return_value=mock_client):

            # Create engine
            engine = VectorSearchEngine(
                host="http://localhost",
                port=8080,
                collection="intents"
            )

            # Test search
            query_vec = mock_embedder.encode("안녕")
            query_vec = query_vec / (np.linalg.norm(query_vec) + 1e-8)

            mock_query.do.return_value = mock_search_response(query_vec, 5)

            results = engine.search(query_vec, top_k=5, threshold=0.5)

            # Verify
            assert len(results) > 0
            assert results[0].intent_id == "greet"


class TestIntentLoader:
    """Integration tests for intent loader"""

    def test_load_from_yaml_file(self, tmp_path):
        """Test loading intents from actual YAML file"""
        # Create temporary YAML file
        yaml_content = """
collection: intents
items:
  - intent_id: test_intent
    utterances: ["test1", "test2"]
    reply_template: "Test response"
    action: null
"""
        yaml_file = tmp_path / "test_intents.yaml"
        yaml_file.write_text(yaml_content, encoding='utf-8')

        # Mock Weaviate client
        mock_client = Mock()

        # Load intents
        loader = IntentLoader(mock_client, "intents")
        intents = loader.load_from_yaml(yaml_file)

        # Verify
        assert len(intents) == 1
        assert intents[0]["intent_id"] == "test_intent"
        assert len(intents[0]["utterances"]) == 2

    def test_load_invalid_yaml(self, tmp_path):
        """Test error handling for invalid YAML"""
        yaml_file = tmp_path / "invalid.yaml"
        yaml_file.write_text("invalid: yaml: content:", encoding='utf-8')

        mock_client = Mock()
        loader = IntentLoader(mock_client, "intents")

        with pytest.raises(Exception):  # YAML parse error
            loader.load_from_yaml(yaml_file)

    def test_index_intent_with_embedder(self, mock_embedder):
        """Test indexing single intent with embeddings"""
        mock_client = Mock()
        mock_client.data_object.create = Mock()

        loader = IntentLoader(mock_client, "intents")

        intent = {
            "intent_id": "greet",
            "utterances": ["hello", "hi"],
            "reply_template": "Hello!",
            "action": None
        }

        success = loader.index_intent(intent, mock_embedder)

        # Verify
        assert success is True
        mock_client.data_object.create.assert_called_once()

        # Check call arguments
        call_args = mock_client.data_object.create.call_args
        assert call_args[1]['class_name'] == "intents"
        assert call_args[1]['data_object']['intent_id'] == "greet"
        assert 'vector' in call_args[1]


class TestEndToEndFlow:
    """End-to-end integration tests"""

    def test_e2e_search_flow_with_mocks(self, sample_intents, mock_embedder):
        """
        Test complete E2E flow:
        1. Load intents
        2. Index with embeddings
        3. Search for query
        4. Render response
        """
        from unittest.mock import Mock, patch

        # Mock Weaviate
        mock_client = Mock()
        mock_client.is_ready.return_value = True
        mock_client.schema.get.return_value = {
            "classes": [{"class": "intents"}]
        }

        # Setup search response
        query_text = "안녕하세요"
        query_vec = mock_embedder.encode(query_text)
        query_vec = query_vec / (np.linalg.norm(query_vec) + 1e-8)

        mock_response = {
            "data": {
                "Get": {
                    "intents": [
                        {
                            "intent_id": "greet",
                            "utterances": ["안녕", "안녕하세요"],
                            "reply_template": "안녕하세요! 무엇을 도와드릴까요?",
                            "action": None,
                            "_additional": {
                                "distance": 0.05,
                                "certainty": 0.95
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

        mock_client.query.get.return_value = mock_query

        # Mock config
        mock_config = Mock()
        mock_config.vdb.host = "http://localhost"
        mock_config.vdb.port = 8080
        mock_config.vdb.collection = "intents"
        mock_config.vdb.topk = 5
        mock_config.vdb.threshold = 0.85

        # Execute E2E flow
        with patch('orchestrator.vector_search.weaviate.Client',
                   return_value=mock_client):
            with patch('orchestrator.svc_vector.get_config',
                       return_value=mock_config):

                # 1. Create vector service
                service = VectorService()

                # 2. Search
                results = service.search(query_vec, top_k=5, threshold=0.85)

                # 3. Verify results
                assert len(results) == 1
                assert results[0]["id"] == "greet"
                assert results[0]["score"] >= 0.85

                # 4. Render response
                reply = service.render_reply(results[0])
                assert reply == "안녕하세요! 무엇을 도와드릴까요?"

    def test_performance_metrics(self, mock_embedder):
        """Test that search meets performance requirements"""
        import time
        from unittest.mock import Mock, patch

        # Setup fast mock
        mock_client = Mock()
        mock_client.is_ready.return_value = True
        mock_client.schema.get.return_value = {
            "classes": [{"class": "intents"}]
        }

        mock_query = Mock()
        mock_query.do.return_value = {
            "data": {"Get": {"intents": []}}
        }
        mock_query.with_additional.return_value = mock_query
        mock_query.with_limit.return_value = mock_query
        mock_query.with_near_vector.return_value = mock_query
        mock_client.query.get.return_value = mock_query

        with patch('orchestrator.vector_search.weaviate.Client',
                   return_value=mock_client):

            engine = VectorSearchEngine(
                host="http://localhost",
                port=8080,
                collection="intents"
            )

            # Measure search time
            query_vec = mock_embedder.encode("test query")

            start = time.time()
            results = engine.search(query_vec, top_k=5)
            elapsed = time.time() - start

            # Should be fast (< 100ms for mocked version)
            assert elapsed < 0.1  # 100ms threshold


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-m", "not integration"])
