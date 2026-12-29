"""
Unit Tests for LLM Service and Fallback Handler - C1

Tests cover:
- LLM service initialization and configuration
- OpenAI, Anthropic, Ollama provider integration
- Fallback handler decision logic
- Error handling and graceful degradation
- Response validation and caching
- Statistics tracking
"""

import pytest
import os
from unittest.mock import Mock, patch, MagicMock
from dataclasses import dataclass

from orchestrator.svc_llm import (
    LLMService, LLMResponse, LLMProviderError,
    LLMTimeoutError, LLMRateLimitError, get_llm_service
)
from orchestrator.fallback_handler import (
    FallbackHandler, FallbackResult, FallbackSource,
    get_fallback_handler
)


# ============================================================================
# LLM Service Tests
# ============================================================================

class TestLLMServiceInit:
    """Test LLM service initialization and configuration"""

    def test_default_initialization(self):
        """Test default configuration"""
        with patch.dict(os.environ, {}, clear=True):
            service = LLMService()
            assert service.provider == "ollama"
            assert service.model == "qwen2.5:3b-instruct"
            assert service.temperature == 0.7
            assert service.max_tokens == 200
            assert service.timeout == 5.0

    def test_custom_configuration(self):
        """Test custom environment configuration"""
        with patch.dict(os.environ, {
            "LLM_PROVIDER": "anthropic",
            "LLM_MODEL": "claude-3-sonnet-20240229",
            "LLM_MAX_TOKENS": "150",
            "LLM_TEMPERATURE": "0.8",
            "LLM_TIMEOUT": "10.0"
        }):
            service = LLMService()
            assert service.provider == "anthropic"
            assert service.model == "claude-3-sonnet-20240229"
            assert service.temperature == 0.8
            assert service.max_tokens == 150
            assert service.timeout == 10.0

    def test_invalid_provider(self):
        """Test invalid provider raises error"""
        with patch.dict(os.environ, {"LLM_PROVIDER": "invalid"}):
            with pytest.raises(ValueError, match="Invalid LLM_PROVIDER"):
                LLMService()

    def test_invalid_temperature(self):
        """Test invalid temperature raises error"""
        with patch.dict(os.environ, {"LLM_TEMPERATURE": "1.5"}):
            with pytest.raises(ValueError, match="LLM_TEMPERATURE must be"):
                LLMService()

    def test_invalid_max_tokens(self):
        """Test invalid max_tokens raises error"""
        with patch.dict(os.environ, {"LLM_MAX_TOKENS": "5000"}):
            with pytest.raises(ValueError, match="LLM_MAX_TOKENS must be"):
                LLMService()


class TestLLMProviders:
    """Test LLM provider integration"""

    @patch('openai.OpenAI')
    def test_openai_success(self, mock_openai):
        """Test successful OpenAI call"""
        # Mock OpenAI response
        mock_response = Mock()
        mock_response.choices = [Mock(message=Mock(content="Hello, how can I help you?"))]
        mock_response.usage = Mock(total_tokens=50)

        mock_client = Mock()
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        with patch.dict(os.environ, {
            "LLM_PROVIDER": "openai",
            "LLM_API_KEY": "sk-test123"
        }):
            service = LLMService()
            response = service.generate_response("안녕하세요")

            assert response.text == "Hello, how can I help you?"
            assert response.model == "gpt-4-turbo"
            assert response.tokens_used == 50
            assert response.provider == "openai"
            assert not response.cached

    @patch('openai.OpenAI')
    def test_openai_timeout(self, mock_openai):
        """Test OpenAI timeout handling"""
        import openai
        import httpx

        mock_client = Mock()
        mock_client.chat.completions.create.side_effect = openai.APITimeoutError(
            request=httpx.Request("POST", "https://example.invalid")
        )
        mock_openai.return_value = mock_client

        with patch.dict(os.environ, {
            "LLM_PROVIDER": "openai",
            "LLM_API_KEY": "sk-test123"
        }):
            service = LLMService()
            with pytest.raises(LLMTimeoutError):
                service.generate_response("안녕하세요")

    @patch('openai.OpenAI')
    def test_openai_rate_limit(self, mock_openai):
        """Test OpenAI rate limit handling"""
        import openai
        import httpx

        mock_client = Mock()
        mock_client.chat.completions.create.side_effect = openai.RateLimitError(
            "Rate limit",
            response=httpx.Response(429, request=httpx.Request("POST", "https://example.invalid")),
            body=None,
        )
        mock_openai.return_value = mock_client

        with patch.dict(os.environ, {
            "LLM_PROVIDER": "openai",
            "LLM_API_KEY": "sk-test123"
        }):
            service = LLMService()
            with pytest.raises(LLMRateLimitError):
                service.generate_response("안녕하세요")

    @patch('httpx.Client')
    def test_ollama_success(self, mock_httpx):
        """Test successful Ollama call"""
        # Mock Ollama response
        mock_response = Mock()
        mock_response.json.return_value = {
            "message": {"content": "Hello, how can I help you?"},
            "eval_count": 30,
            "prompt_eval_count": 20
        }
        mock_response.raise_for_status.return_value = None

        mock_client = MagicMock()
        mock_client.__enter__.return_value.post.return_value = mock_response
        mock_httpx.return_value = mock_client

        with patch.dict(os.environ, {"LLM_PROVIDER": "ollama"}):
            service = LLMService()
            response = service.generate_response("안녕하세요")

            assert response.text == "Hello, how can I help you?"
            assert response.tokens_used == 50
            assert response.provider == "ollama"


class TestLLMCaching:
    """Test LLM response caching"""

    @patch('openai.OpenAI')
    def test_cache_hit(self, mock_openai):
        """Test cache hit returns cached response"""
        mock_response = Mock()
        mock_response.choices = [Mock(message=Mock(content="Cached response"))]
        mock_response.usage = Mock(total_tokens=50)

        mock_client = Mock()
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        with patch.dict(os.environ, {
            "LLM_PROVIDER": "openai",
            "LLM_API_KEY": "sk-test123",
            "LLM_CACHE_ENABLED": "true"
        }):
            service = LLMService()

            # First call - cache miss
            response1 = service.generate_response("Hello")
            assert not response1.cached

            # Second call - cache hit
            response2 = service.generate_response("Hello")
            assert response2.cached
            assert response2.text == "Cached response"

            # Should only call API once
            assert mock_client.chat.completions.create.call_count == 1

    @patch('openai.OpenAI')
    def test_cache_disabled(self, mock_openai):
        """Test caching can be disabled"""
        mock_response = Mock()
        mock_response.choices = [Mock(message=Mock(content="Response"))]
        mock_response.usage = Mock(total_tokens=50)

        mock_client = Mock()
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        with patch.dict(os.environ, {
            "LLM_PROVIDER": "openai",
            "LLM_API_KEY": "sk-test123",
            "LLM_CACHE_ENABLED": "false"
        }):
            service = LLMService()

            response1 = service.generate_response("Hello")
            response2 = service.generate_response("Hello")

            # Should call API twice
            assert mock_client.chat.completions.create.call_count == 2
            assert not response1.cached
            assert not response2.cached


class TestLLMBackoff:
    """Test LLM backoff method"""

    @patch('openai.OpenAI')
    def test_backoff_success(self, mock_openai):
        """Test backoff returns text on success"""
        mock_response = Mock()
        mock_response.choices = [Mock(message=Mock(content="Backoff response"))]
        mock_response.usage = Mock(total_tokens=50)

        mock_client = Mock()
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        with patch.dict(os.environ, {
            "LLM_PROVIDER": "openai",
            "LLM_API_KEY": "sk-test123"
        }):
            service = LLMService()
            result = service.backoff("안녕하세요")

            assert result == "Backoff response"

    @patch('openai.OpenAI')
    def test_backoff_error_graceful_degradation(self, mock_openai):
        """Test backoff graceful degradation on error"""
        mock_client = Mock()
        mock_client.chat.completions.create.side_effect = Exception("API Error")
        mock_openai.return_value = mock_client

        with patch.dict(os.environ, {
            "LLM_PROVIDER": "openai",
            "LLM_API_KEY": "sk-test123"
        }):
            service = LLMService()
            result = service.backoff("안녕하세요")

            # Should return default fallback message
            assert "죄송합니다" in result


class TestLLMResponseValidation:
    """Test LLM response validation"""

    @patch('openai.OpenAI')
    def test_truncate_long_response(self, mock_openai):
        """Test long responses are truncated"""
        long_text = "x" * 600  # Exceeds default max length of 500

        mock_response = Mock()
        mock_response.choices = [Mock(message=Mock(content=long_text))]
        mock_response.usage = Mock(total_tokens=100)

        mock_client = Mock()
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        with patch.dict(os.environ, {
            "LLM_PROVIDER": "openai",
            "LLM_API_KEY": "sk-test123"
        }):
            service = LLMService()
            response = service.generate_response("Test")

            # Should be truncated to 500 + "..."
            assert len(response.text) == 503
            assert response.text.endswith("...")

    @patch('openai.OpenAI')
    def test_empty_response_raises_error(self, mock_openai):
        """Test empty response raises error"""
        mock_response = Mock()
        mock_response.choices = [Mock(message=Mock(content=""))]
        mock_response.usage = Mock(total_tokens=10)

        mock_client = Mock()
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        with patch.dict(os.environ, {
            "LLM_PROVIDER": "openai",
            "LLM_API_KEY": "sk-test123"
        }):
            service = LLMService()
            with pytest.raises(LLMProviderError, match="Empty response"):
                service.generate_response("Test")


# ============================================================================
# Fallback Handler Tests
# ============================================================================

class TestFallbackHandlerInit:
    """Test fallback handler initialization"""

    def test_default_initialization(self):
        """Test default configuration"""
        with patch.dict(os.environ, {}, clear=True):
            with patch('orchestrator.fallback_handler.get_llm_service'):
                handler = FallbackHandler()
                assert handler.intent_thresh == 0.75
                assert handler.fallback_thresh == 0.50
                assert handler.fallback_enabled is True
                assert handler.max_history == 5

    def test_custom_configuration(self):
        """Test custom environment configuration"""
        with patch.dict(os.environ, {
            "INTENT_THRESH": "0.80",
            "FALLBACK_THRESH": "0.60",
            "FALLBACK_ENABLED": "false",
            "FALLBACK_MAX_HISTORY": "10"
        }):
            handler = FallbackHandler()
            assert handler.intent_thresh == 0.80
            assert handler.fallback_thresh == 0.60
            assert handler.fallback_enabled is False
            assert handler.max_history == 10


class TestFallbackDecisionLogic:
    """Test fallback handler decision logic"""

    def test_high_confidence_intent_match(self):
        """Test high confidence intent match uses template"""
        with patch.dict(os.environ, {"INTENT_THRESH": "0.75"}):
            with patch('orchestrator.fallback_handler.get_llm_service'):
                handler = FallbackHandler()

                result = handler.handle_fallback(
                    user_text="지금 몇 시야",
                    matched_intent_id="time.current",
                    matched_confidence=0.85,
                    matched_template="현재 시각은 14:30입니다."
                )

                assert result.source == FallbackSource.INTENT_MATCH
                assert result.response_text == "현재 시각은 14:30입니다."
                assert result.confidence == 0.85
                assert result.intent_id == "time.current"

    def test_low_confidence_llm_fallback(self):
        """Test low confidence triggers LLM fallback"""
        mock_llm_service = Mock()
        mock_llm_response = LLMResponse(
            text="I understand you're asking about the time.",
            model="gpt-4-turbo",
            tokens_used=25,
            latency_ms=500.0,
            provider="openai"
        )
        mock_llm_service.generate_response.return_value = mock_llm_response

        with patch.dict(os.environ, {
            "INTENT_THRESH": "0.75",
            "FALLBACK_THRESH": "0.50"
        }):
            with patch('orchestrator.fallback_handler.get_llm_service', return_value=mock_llm_service):
                handler = FallbackHandler()

                result = handler.handle_fallback(
                    user_text="What time is it?",
                    matched_intent_id="time.current",
                    matched_confidence=0.65,
                    matched_template="Current time is 2:30 PM"
                )

                assert result.source == FallbackSource.LLM_FALLBACK
                assert result.response_text == "I understand you're asking about the time."
                assert result.metadata["llm_model"] == "gpt-4-turbo"
                assert result.metadata["llm_tokens"] == 25

    def test_very_low_confidence_default_message(self):
        """Test very low confidence uses default message"""
        with patch.dict(os.environ, {
            "INTENT_THRESH": "0.75",
            "FALLBACK_THRESH": "0.50"
        }):
            with patch('orchestrator.fallback_handler.get_llm_service'):
                handler = FallbackHandler()

                result = handler.handle_fallback(
                    user_text="asdf qwerty xyz",
                    matched_intent_id=None,
                    matched_confidence=0.30,
                    matched_template=None
                )

                assert result.source == FallbackSource.DEFAULT_MESSAGE
                assert "죄송합니다" in result.response_text
                assert result.confidence == 0.30

    def test_no_template_triggers_llm(self):
        """Test high confidence but no template triggers LLM"""
        mock_llm_service = Mock()
        mock_llm_response = LLMResponse(
            text="Generated response",
            model="gpt-4-turbo",
            tokens_used=20,
            latency_ms=400.0,
            provider="openai"
        )
        mock_llm_service.generate_response.return_value = mock_llm_response

        with patch.dict(os.environ, {"INTENT_THRESH": "0.75"}):
            with patch('orchestrator.fallback_handler.get_llm_service', return_value=mock_llm_service):
                handler = FallbackHandler()

                result = handler.handle_fallback(
                    user_text="Test query",
                    matched_intent_id="test.intent",
                    matched_confidence=0.85,
                    matched_template=None  # No template available
                )

                assert result.source == FallbackSource.LLM_FALLBACK
                assert result.response_text == "Generated response"


class TestFallbackErrorHandling:
    """Test fallback error handling"""

    def test_llm_error_falls_back_to_default(self):
        """Test LLM error gracefully falls back to default message"""
        mock_llm_service = Mock()
        mock_llm_service.generate_response.side_effect = LLMProviderError("API Error")

        with patch.dict(os.environ, {
            "INTENT_THRESH": "0.75",
            "FALLBACK_THRESH": "0.50"
        }):
            with patch('orchestrator.fallback_handler.get_llm_service', return_value=mock_llm_service):
                handler = FallbackHandler()

                result = handler.handle_fallback(
                    user_text="Test query",
                    matched_intent_id="test.intent",
                    matched_confidence=0.65,
                    matched_template=None
                )

                # Should fall back to default message
                assert result.source == FallbackSource.DEFAULT_MESSAGE
                assert "죄송합니다" in result.response_text


class TestFallbackStatistics:
    """Test fallback statistics tracking"""

    def test_statistics_tracking(self):
        """Test statistics are tracked correctly"""
        mock_llm_service = Mock()
        mock_llm_response = LLMResponse(
            text="LLM response",
            model="gpt-4-turbo",
            tokens_used=20,
            latency_ms=400.0,
            provider="openai"
        )
        mock_llm_service.generate_response.return_value = mock_llm_response

        with patch.dict(os.environ, {}):
            with patch('orchestrator.fallback_handler.get_llm_service', return_value=mock_llm_service):
                handler = FallbackHandler()

                # 1 intent match
                handler.handle_fallback("query1", "intent1", 0.85, "response1")

                # 1 LLM fallback
                handler.handle_fallback("query2", "intent2", 0.65, None)

                # 1 default fallback
                handler.handle_fallback("query3", "intent3", 0.30, None)

                stats = handler.get_stats()

                assert stats["total_requests"] == 3
                assert stats["intent_matches"] == 1
                assert stats["llm_fallbacks"] == 1
                assert stats["default_fallbacks"] == 1
                assert stats["fallback_rate"] == pytest.approx(0.666, rel=0.01)

    def test_reset_statistics(self):
        """Test statistics reset"""
        with patch.dict(os.environ, {}):
            with patch('orchestrator.fallback_handler.get_llm_service'):
                handler = FallbackHandler()

                handler.handle_fallback("query1", "intent1", 0.85, "response1")

                stats_before = handler.get_stats()
                assert stats_before["total_requests"] == 1

                handler.reset_stats()

                stats_after = handler.get_stats()
                assert stats_after["total_requests"] == 0


# ============================================================================
# Integration Tests (Fallback Handler + LLM Service)
# ============================================================================

class TestFallbackIntegration:
    """Test integrated fallback handler and LLM service"""

    @patch('openai.OpenAI')
    def test_end_to_end_llm_fallback(self, mock_openai):
        """Test complete LLM fallback flow"""
        # Mock OpenAI response
        mock_response = Mock()
        mock_response.choices = [Mock(message=Mock(content="I understand your question about time."))]
        mock_response.usage = Mock(total_tokens=30)

        mock_client = Mock()
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        with patch.dict(os.environ, {
            "LLM_PROVIDER": "openai",
            "LLM_API_KEY": "sk-test123",
            "INTENT_THRESH": "0.75",
            "FALLBACK_THRESH": "0.50"
        }):
            # Bypass the process-wide default Ollama singleton; every provider call stays mocked.
            with patch('orchestrator.fallback_handler.get_llm_service',
                       return_value=LLMService(provider="openai")):
                handler = FallbackHandler()

            result = handler.handle_fallback(
                user_text="What's the time?",
                matched_intent_id="time.current",
                matched_confidence=0.65,
                matched_template=None
            )

            # Verify LLM was called
            assert mock_client.chat.completions.create.called
            assert result.source == FallbackSource.LLM_FALLBACK
            assert result.response_text == "I understand your question about time."
            assert result.metadata["llm_tokens"] == 30
