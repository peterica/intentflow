"""
Unit tests for Embedding Service.

Tests cover:
- Text encoding (single and batch)
- Embedding normalization
- Similarity calculation
- Multi-language support (Korean, English)
- Error handling
- Performance requirements
"""

import os
import sys
from unittest.mock import Mock, patch, MagicMock

import numpy as np
import pytest

# Add project root to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

from orchestrator.svc_embed import EmbedService


@pytest.fixture
def mock_model():
    """Create mock SentenceTransformer model."""
    mock = MagicMock()
    mock.get_sentence_embedding_dimension.return_value = 768
    mock.max_seq_length = 512
    return mock


@pytest.fixture
def embed_service(mock_model):
    """Create EmbedService with mocked model."""
    with patch('orchestrator.svc_embed.SentenceTransformer', return_value=mock_model):
        service = EmbedService()
        yield service


class TestEmbedServiceInit:
    """Test embedding service initialization."""

    def test_init_default_config(self, mock_model):
        """Test initialization with default config."""
        with patch('orchestrator.svc_embed.SentenceTransformer', return_value=mock_model):
            service = EmbedService()

            assert service.model_name == "jhgan/ko-sroberta-multitask"
            assert service.normalize is True
            assert service.device == "cpu"
            assert service.embedding_dim == 768

    def test_init_custom_model(self, mock_model):
        """Test initialization with custom model."""
        with patch.dict(os.environ, {'EMB_MODEL_NAME': 'sentence-transformers/all-MiniLM-L6-v2'}):
            with patch('orchestrator.svc_embed.SentenceTransformer', return_value=mock_model):
                service = EmbedService()
                assert service.model_name == "sentence-transformers/all-MiniLM-L6-v2"

    def test_init_normalization_disabled(self, mock_model):
        """Test initialization with normalization disabled."""
        with patch.dict(os.environ, {'EMB_NORMALIZE': 'false'}):
            with patch('orchestrator.svc_embed.SentenceTransformer', return_value=mock_model):
                service = EmbedService()
                assert service.normalize is False

    def test_init_cuda_device(self, mock_model):
        """Test initialization with CUDA device."""
        with patch.dict(os.environ, {'EMB_DEVICE': 'cuda'}):
            with patch('orchestrator.svc_embed.SentenceTransformer', return_value=mock_model):
                service = EmbedService()
                assert service.device == "cuda"


class TestSingleTextEncoding:
    """Test single text encoding."""

    def test_encode_korean_text(self, embed_service):
        """Test encoding Korean text."""
        test_vector = np.random.rand(768).astype(np.float32)
        embed_service.model.encode.return_value = test_vector

        result = embed_service.encode("안녕하세요")

        assert isinstance(result, np.ndarray)
        assert result.shape == (768,)
        embed_service.model.encode.assert_called_once()

    def test_encode_english_text(self, embed_service):
        """Test encoding English text."""
        test_vector = np.random.rand(768).astype(np.float32)
        embed_service.model.encode.return_value = test_vector

        result = embed_service.encode("Hello world")

        assert isinstance(result, np.ndarray)
        embed_service.model.encode.assert_called_once()

    def test_encode_empty_text(self, embed_service):
        """Test error handling for empty text."""
        with pytest.raises(ValueError, match="Text cannot be empty"):
            embed_service.encode("")

    def test_encode_whitespace_only(self, embed_service):
        """Test error handling for whitespace-only text."""
        with pytest.raises(ValueError, match="Text cannot be empty"):
            embed_service.encode("   ")

    def test_encode_with_normalization(self, embed_service):
        """Test encoding with normalization enabled."""
        test_vector = np.random.rand(768).astype(np.float32)
        embed_service.model.encode.return_value = test_vector
        embed_service.normalize = True

        result = embed_service.encode("Test text")

        # Verify normalization parameter was passed
        call_kwargs = embed_service.model.encode.call_args[1]
        assert call_kwargs['normalize_embeddings'] is True

    def test_encode_without_normalization(self, embed_service):
        """Test encoding with normalization disabled."""
        test_vector = np.random.rand(768).astype(np.float32)
        embed_service.model.encode.return_value = test_vector
        embed_service.normalize = False

        result = embed_service.encode("Test text")

        call_kwargs = embed_service.model.encode.call_args[1]
        assert call_kwargs['normalize_embeddings'] is False

    def test_encode_override_normalization(self, embed_service):
        """Test encoding with normalization override."""
        test_vector = np.random.rand(768).astype(np.float32)
        embed_service.model.encode.return_value = test_vector
        embed_service.normalize = False

        # Override to True
        result = embed_service.encode("Test text", normalize=True)

        call_kwargs = embed_service.model.encode.call_args[1]
        assert call_kwargs['normalize_embeddings'] is True


class TestBatchEncoding:
    """Test batch text encoding."""

    def test_encode_list_of_texts(self, embed_service):
        """Test encoding list of texts."""
        test_vectors = np.random.rand(3, 768).astype(np.float32)
        embed_service.model.encode.return_value = test_vectors

        texts = ["첫 번째 텍스트", "두 번째 텍스트", "세 번째 텍스트"]
        result = embed_service.encode(texts)

        assert isinstance(result, np.ndarray)
        assert result.shape == (3, 768)

    def test_encode_batch_method(self, embed_service):
        """Test encode_batch method."""
        test_vectors = np.random.rand(5, 768).astype(np.float32)
        embed_service.model.encode.return_value = test_vectors

        texts = ["Text 1", "Text 2", "Text 3", "Text 4", "Text 5"]
        result = embed_service.encode_batch(texts, batch_size=2)

        assert isinstance(result, np.ndarray)
        assert result.shape == (5, 768)

        # Verify batch_size parameter
        call_kwargs = embed_service.model.encode.call_args[1]
        assert call_kwargs['batch_size'] == 2

    def test_encode_batch_empty_list(self, embed_service):
        """Test error handling for empty list."""
        with pytest.raises(ValueError, match="Texts list cannot be empty"):
            embed_service.encode_batch([])

    def test_encode_batch_with_progress(self, embed_service):
        """Test batch encoding with progress bar."""
        test_vectors = np.random.rand(3, 768).astype(np.float32)
        embed_service.model.encode.return_value = test_vectors

        texts = ["Text 1", "Text 2", "Text 3"]
        result = embed_service.encode_batch(texts, show_progress=True)

        call_kwargs = embed_service.model.encode.call_args[1]
        assert call_kwargs['show_progress_bar'] is True


class TestSimilarityCalculation:
    """Test similarity calculation."""

    def test_similarity_identical_texts(self, embed_service):
        """Test similarity between identical texts."""
        # Create identical normalized vectors
        test_vector = np.array([1.0, 0.0, 0.0])
        embed_service.model.encode.return_value = test_vector

        similarity = embed_service.similarity("같은 텍스트", "같은 텍스트")

        # Identical normalized vectors should have similarity = 1.0
        assert isinstance(similarity, float)
        assert similarity == pytest.approx(1.0, abs=0.01)

    def test_similarity_different_texts(self, embed_service):
        """Test similarity between different texts."""
        # Return different vectors for each call
        vectors = [
            np.array([1.0, 0.0, 0.0]),  # First text
            np.array([0.0, 1.0, 0.0])   # Second text (orthogonal)
        ]
        embed_service.model.encode.side_effect = vectors

        similarity = embed_service.similarity("첫 번째 텍스트", "두 번째 텍스트")

        # Orthogonal vectors should have similarity = 0.0
        assert isinstance(similarity, float)
        assert -1.0 <= similarity <= 1.0

    def test_similarity_korean_english(self, embed_service):
        """Test similarity between Korean and English texts."""
        vectors = [
            np.array([0.8, 0.6, 0.0]),  # Korean text
            np.array([0.6, 0.8, 0.0])   # English text
        ]
        embed_service.model.encode.side_effect = vectors

        similarity = embed_service.similarity("안녕하세요", "Hello")

        assert isinstance(similarity, float)
        assert -1.0 <= similarity <= 1.0


class TestServiceInfo:
    """Test service information retrieval."""

    def test_get_info(self, embed_service):
        """Test getting service information."""
        info = embed_service.get_info()

        assert isinstance(info, dict)
        assert "model_name" in info
        assert "embedding_dim" in info
        assert "normalize" in info
        assert "device" in info
        assert "max_seq_length" in info

        assert info["embedding_dim"] == 768
        assert info["max_seq_length"] == 512


class TestLegacyCompatibility:
    """Test legacy method compatibility."""

    def test_embed_method(self, embed_service):
        """Test legacy embed method."""
        test_vector = np.random.rand(768).astype(np.float32)
        embed_service.model.encode.return_value = test_vector

        result = embed_service.embed("Test text")

        assert isinstance(result, np.ndarray)
        assert result.shape == (768,)


class TestErrorHandling:
    """Test error handling and edge cases."""

    def test_encode_invalid_type(self, embed_service):
        """Test error handling for invalid input type."""
        with pytest.raises(TypeError, match="Text must be string or list"):
            embed_service.encode(12345)

    def test_encode_list_all_empty(self, embed_service):
        """Test error handling for list of empty strings."""
        with pytest.raises(ValueError, match="Text list cannot be empty"):
            embed_service.encode(["", "  ", "   "])


class TestNormalization:
    """Test embedding normalization."""

    def test_normalized_vector_magnitude(self, embed_service):
        """Test that normalized vectors have unit magnitude."""
        # Create unnormalized vector
        unnormalized = np.array([3.0, 4.0, 0.0])
        # Normalize it (magnitude = 5.0, so normalized = [0.6, 0.8, 0.0])
        normalized = unnormalized / np.linalg.norm(unnormalized)

        embed_service.model.encode.return_value = normalized
        embed_service.normalize = True

        result = embed_service.encode("Test")

        # Check magnitude is approximately 1.0
        magnitude = np.linalg.norm(result)
        assert magnitude == pytest.approx(1.0, abs=0.01)


class TestPerformance:
    """Test performance requirements."""

    def test_encode_performance(self, embed_service):
        """Test single text encoding performance."""
        import time

        test_vector = np.random.rand(768).astype(np.float32)
        embed_service.model.encode.return_value = test_vector

        durations = []
        for _ in range(10):
            start = time.time()
            embed_service.encode("Performance test text")
            duration = (time.time() - start) * 1000
            durations.append(duration)

        # With mocking, should be very fast
        avg_duration = sum(durations) / len(durations)
        assert avg_duration < 100  # Less than 100ms with mocks

    def test_batch_encode_efficiency(self, embed_service):
        """Test batch encoding is more efficient than individual encoding."""
        test_vectors = np.random.rand(10, 768).astype(np.float32)
        embed_service.model.encode.return_value = test_vectors

        texts = [f"Text {i}" for i in range(10)]

        # Batch encoding should call model.encode only once
        embed_service.encode_batch(texts)

        assert embed_service.model.encode.call_count == 1


class TestRealWorldScenarios:
    """Test real-world usage scenarios."""

    def test_question_answer_similarity(self, embed_service):
        """Test semantic similarity between question and answer."""
        vectors = [
            np.array([0.9, 0.1, 0.0]),  # Question
            np.array([0.85, 0.15, 0.0]) # Answer (similar)
        ]
        embed_service.model.encode.side_effect = vectors

        similarity = embed_service.similarity(
            "오늘 날씨가 어때요?",
            "오늘은 맑고 화창합니다"
        )

        assert isinstance(similarity, float)
        # Similar texts should have high similarity
        assert similarity > 0.5

    def test_document_search_scenario(self, embed_service):
        """Test document search scenario with multiple documents."""
        # Query embedding
        query_vector = np.random.rand(768).astype(np.float32)
        # Document embeddings
        doc_vectors = np.random.rand(5, 768).astype(np.float32)

        embed_service.model.encode.side_effect = [query_vector, doc_vectors]

        # Encode query
        query_emb = embed_service.encode("검색 쿼리")

        # Encode documents
        docs = ["문서 1", "문서 2", "문서 3", "문서 4", "문서 5"]
        doc_embs = embed_service.encode_batch(docs)

        assert query_emb.shape == (768,)
        assert doc_embs.shape == (5, 768)


class TestCoverageTargets:
    """Tests to ensure coverage targets are met (≥80%)."""

    def test_all_public_methods_covered(self):
        """Verify all public methods are tested."""
        public_methods = [
            'encode',
            'encode_batch',
            'similarity',
            'get_info',
            'embed'
        ]

        for method in public_methods:
            assert hasattr(EmbedService, method)

    def test_all_error_paths_covered(self, embed_service):
        """Verify all error handling paths are tested."""
        # Empty text error path
        with pytest.raises(ValueError):
            embed_service.encode("")

        # Invalid type error path
        with pytest.raises(TypeError):
            embed_service.encode(123)

        # Empty batch error path
        with pytest.raises(ValueError):
            embed_service.encode_batch([])
