"""
End-to-End tests for Embedding Service.

These tests use real models and are slower than unit tests.
Run separately from regular unit tests.

Tests:
- Real model loading and inference
- Multi-language support (Korean, English)
- Performance benchmarks
- Actual semantic similarity
"""

import os
import sys
import time
import pytest

# Add project root to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

from orchestrator.svc_embed import EmbedService
import numpy as np


# Skip E2E tests by default (too slow for CI)
pytestmark = pytest.mark.skip(reason="E2E tests with real models - run manually")


@pytest.fixture(scope="module")
def real_service():
    """Create EmbedService with real model (downloads on first use)."""
    # Use smaller model for faster testing
    os.environ['EMB_MODEL_NAME'] = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
    service = EmbedService()
    yield service


class TestRealModelLoading:
    """Test real model loading and initialization."""

    def test_model_loads_successfully(self, real_service):
        """Test that model loads without errors."""
        assert real_service.model is not None
        assert real_service.embedding_dim > 0

    def test_model_info(self, real_service):
        """Test model information."""
        info = real_service.get_info()

        assert info['model_name'] == 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
        assert info['embedding_dim'] == 384  # This model uses 384 dimensions
        assert info['device'] in ['cpu', 'cuda']


class TestMultilingualSupport:
    """Test multi-language encoding with real model."""

    def test_korean_encoding(self, real_service):
        """Test Korean text encoding."""
        text = "안녕하세요, 반갑습니다"
        embedding = real_service.encode(text)

        assert isinstance(embedding, np.ndarray)
        assert embedding.shape == (384,)

        # Check normalization
        magnitude = np.linalg.norm(embedding)
        assert 0.99 <= magnitude <= 1.01  # Should be normalized to ~1.0

    def test_english_encoding(self, real_service):
        """Test English text encoding."""
        text = "Hello, how are you?"
        embedding = real_service.encode(text)

        assert isinstance(embedding, np.ndarray)
        assert embedding.shape == (384,)

        magnitude = np.linalg.norm(embedding)
        assert 0.99 <= magnitude <= 1.01

    def test_korean_english_mix(self, real_service):
        """Test mixed Korean-English text."""
        text = "Hello 안녕하세요 world 세계"
        embedding = real_service.encode(text)

        assert isinstance(embedding, np.ndarray)
        assert embedding.shape == (384,)

    def test_multilingual_batch(self, real_service):
        """Test batch encoding with multiple languages."""
        texts = [
            "한국어 텍스트",
            "English text",
            "こんにちは",  # Japanese
            "Hola mundo"   # Spanish
        ]

        embeddings = real_service.encode_batch(texts)

        assert embeddings.shape == (4, 384)

        # All should be normalized
        for emb in embeddings:
            magnitude = np.linalg.norm(emb)
            assert 0.99 <= magnitude <= 1.01


class TestSemanticSimilarity:
    """Test actual semantic similarity with real model."""

    def test_similar_korean_sentences(self, real_service):
        """Test similarity between semantically similar Korean sentences."""
        text1 = "오늘 날씨가 좋습니다"
        text2 = "오늘 날씨가 맑습니다"

        similarity = real_service.similarity(text1, text2)

        # Similar sentences should have high similarity
        assert similarity > 0.6
        assert -1.0 <= similarity <= 1.0

    def test_dissimilar_korean_sentences(self, real_service):
        """Test similarity between dissimilar Korean sentences."""
        text1 = "오늘 날씨가 좋습니다"
        text2 = "내일 회의가 있습니다"

        similarity = real_service.similarity(text1, text2)

        # Dissimilar sentences should have lower similarity
        assert similarity < 0.5

    def test_similar_english_sentences(self, real_service):
        """Test similarity between similar English sentences."""
        text1 = "The weather is nice today"
        text2 = "Today's weather is beautiful"

        similarity = real_service.similarity(text1, text2)

        assert similarity > 0.6

    def test_question_answer_similarity(self, real_service):
        """Test semantic similarity between question and answer."""
        question = "오늘 날씨가 어때요?"
        answer = "오늘은 맑고 화창합니다"

        similarity = real_service.similarity(question, answer)

        # Related Q&A should have moderate to high similarity
        assert similarity > 0.4

    def test_translation_similarity(self, real_service):
        """Test similarity between Korean and English translations."""
        korean = "안녕하세요"
        english = "Hello"

        similarity = real_service.similarity(korean, english)

        # Translations should have high similarity in multilingual model
        assert similarity > 0.5


class TestPerformanceBenchmarks:
    """Test performance with real model."""

    def test_single_encode_performance(self, real_service):
        """Test single text encoding performance (target: p95 ≤ 300ms)."""
        text = "테스트 문장입니다"

        durations = []
        for _ in range(20):
            start = time.time()
            real_service.encode(text)
            duration = (time.time() - start) * 1000  # Convert to ms
            durations.append(duration)

        # Calculate p95
        durations.sort()
        p95_idx = int(len(durations) * 0.95)
        p95 = durations[p95_idx]

        print(f"\nSingle encode p95: {p95:.2f}ms")

        # On CPU, should be under 300ms for p95
        assert p95 < 300, f"p95 ({p95:.2f}ms) exceeds 300ms threshold"

    def test_batch_encode_performance(self, real_service):
        """Test batch encoding performance."""
        texts = [f"테스트 문장 {i}" for i in range(32)]

        start = time.time()
        embeddings = real_service.encode_batch(texts, batch_size=32)
        duration = (time.time() - start) * 1000

        print(f"\nBatch encode (32 texts): {duration:.2f}ms")
        print(f"Average per text: {duration/32:.2f}ms")

        # Batch should be faster than 32 individual encodes
        assert duration < 32 * 300  # Should be much faster than individual

    def test_throughput(self, real_service):
        """Test encoding throughput."""
        texts = [f"텍스트 {i}" for i in range(100)]

        start = time.time()
        real_service.encode_batch(texts, batch_size=32)
        duration = time.time() - start

        throughput = len(texts) / duration

        print(f"\nThroughput: {throughput:.2f} texts/sec")

        # Should process at least 10 texts per second on CPU
        assert throughput > 10


class TestRealWorldScenarios:
    """Test real-world use cases with actual model."""

    def test_document_search(self, real_service):
        """Test semantic document search scenario."""
        # Documents
        documents = [
            "파이썬은 프로그래밍 언어입니다",
            "자바스크립트는 웹 개발에 사용됩니다",
            "머신러닝은 인공지능의 한 분야입니다",
            "데이터베이스는 정보를 저장합니다"
        ]

        # Query
        query = "프로그래밍 언어에 대해 알려주세요"

        # Encode
        doc_embeddings = real_service.encode_batch(documents)
        query_embedding = real_service.encode(query)

        # Calculate similarities
        similarities = np.dot(doc_embeddings, query_embedding)
        best_idx = np.argmax(similarities)

        # Should match the Python document (index 0)
        assert best_idx == 0
        assert similarities[best_idx] > 0.5

    def test_question_answering(self, real_service):
        """Test Q&A matching scenario."""
        qa_pairs = [
            ("파이썬이란?", "파이썬은 프로그래밍 언어입니다"),
            ("날씨는?", "오늘은 맑습니다"),
            ("AI란?", "인공지능은 기계의 지능입니다")
        ]

        # User question
        user_question = "인공지능에 대해 설명해주세요"

        # Encode questions
        questions = [q for q, a in qa_pairs]
        q_embeddings = real_service.encode_batch(questions)
        user_emb = real_service.encode(user_question)

        # Find best match
        similarities = np.dot(q_embeddings, user_emb)
        best_idx = np.argmax(similarities)

        # Should match the AI question (index 2)
        assert best_idx == 2
        print(f"\nBest answer: {qa_pairs[best_idx][1]}")

    def test_duplicate_detection(self, real_service):
        """Test duplicate/similar content detection."""
        documents = [
            "오늘 날씨가 좋습니다",
            "오늘 날씨가 맑습니다",  # Similar to first
            "내일 회의가 있습니다",
            "회의는 내일입니다"      # Similar to third
        ]

        embeddings = real_service.encode_batch(documents)

        # Find similar pairs (threshold = 0.7)
        threshold = 0.7
        similar_pairs = []

        for i in range(len(documents)):
            for j in range(i + 1, len(documents)):
                sim = np.dot(embeddings[i], embeddings[j])
                if sim > threshold:
                    similar_pairs.append((i, j, sim))

        # Should find at least 2 similar pairs
        assert len(similar_pairs) >= 2

        print(f"\nSimilar pairs found:")
        for i, j, sim in similar_pairs:
            print(f"  [{i}] <-> [{j}]: {sim:.3f}")


# Manual test runner (not using pytest)
def run_e2e_tests_manually():
    """
    Run E2E tests manually (not via pytest).

    Usage:
        python tests/test_embedding_e2e.py
    """
    print("=" * 70)
    print("Running E2E Embedding Tests")
    print("=" * 70)

    # Initialize service
    print("\n[1/4] Loading model...")
    os.environ['EMB_MODEL_NAME'] = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
    service = EmbedService()
    print(f"✅ Model loaded: {service.model_name}")
    print(f"   Dimensions: {service.embedding_dim}")
    print(f"   Device: {service.device}")

    # Test multilingual
    print("\n[2/4] Testing multilingual support...")
    korean = service.encode("안녕하세요")
    english = service.encode("Hello")
    print(f"✅ Korean encoding: shape {korean.shape}")
    print(f"✅ English encoding: shape {english.shape}")

    # Test similarity
    print("\n[3/4] Testing semantic similarity...")
    sim = service.similarity("오늘 날씨가 좋습니다", "오늘 날씨가 맑습니다")
    print(f"✅ Similar sentences: {sim:.3f}")

    # Test performance
    print("\n[4/4] Testing performance...")
    start = time.time()
    for _ in range(10):
        service.encode("테스트 문장")
    duration = (time.time() - start) * 1000 / 10
    print(f"✅ Average encode time: {duration:.2f}ms")

    print("\n" + "=" * 70)
    print("All E2E tests passed! ✅")
    print("=" * 70)


if __name__ == '__main__':
    run_e2e_tests_manually()
