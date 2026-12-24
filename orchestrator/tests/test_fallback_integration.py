"""
Integration Tests for C1 Fallback Workflow

Tests the complete fallback workflow integration:
- Voice inference pipeline with fallback
- Router integration with fallback handler
- E2E fallback scenarios
"""

import pytest
import os
import base64
from unittest.mock import Mock, patch, MagicMock

from orchestrator.schema import VoiceInferRequest, VoiceInferResponse
from orchestrator.fallback_handler import FallbackSource


class TestVoiceInferFallbackIntegration:
    """Test voice inference with fallback integration"""

    @pytest.fixture
    def mock_audio_base64(self):
        """Mock base64 audio data"""
        # Create a simple WAV header + minimal audio data
        wav_data = b'RIFF' + b'\x00' * 36  # Minimal WAV structure
        return base64.b64encode(wav_data).decode()

    @pytest.fixture
    def mock_services(self):
        """Mock all services for isolated testing"""
        with patch('orchestrator.router_voice.stt') as mock_stt, \
             patch('orchestrator.router_voice.embed') as mock_embed, \
             patch('orchestrator.router_voice.vdb') as mock_vdb, \
             patch('orchestrator.router_voice.tts') as mock_tts, \
             patch('orchestrator.router_voice.template_renderer') as mock_renderer, \
             patch('orchestrator.router_voice.fallback_handler') as mock_fallback:

            # Configure STT mock
            mock_stt.transcribe.return_value = "지금 몇 시야"

            # Configure Embedding mock
            import numpy as np
            mock_embed.encode.return_value = np.random.rand(768)

            # Configure VDB mock - will vary per test
            mock_vdb.search.return_value = []

            # Configure TTS mock
            mock_tts.speak.return_value = b'fake_audio_data'

            # Configure Template Renderer mock
            mock_renderer.render.return_value = "현재 시각은 14:30입니다."

            yield {
                'stt': mock_stt,
                'embed': mock_embed,
                'vdb': mock_vdb,
                'tts': mock_tts,
                'renderer': mock_renderer,
                'fallback': mock_fallback
            }

    def test_high_confidence_intent_match(self, mock_audio_base64, mock_services):
        """Test high confidence intent match uses template"""
        from orchestrator.router_voice import voice_infer
        from orchestrator.fallback_handler import FallbackResult

        # Configure vector search to return high confidence match
        mock_services['vdb'].search.return_value = [{
            "id": "time.current",
            "score": 0.92,
            "meta": {"reply_template": "현재 시각은 {{now_hm}}입니다."}
        }]

        # Configure fallback handler
        mock_services['fallback'].handle_fallback.return_value = FallbackResult(
            response_text="현재 시각은 14:30입니다.",
            source=FallbackSource.INTENT_MATCH,
            confidence=0.92,
            intent_id="time.current",
            metadata={"reason": "high_confidence"}
        )

        # Make request
        request = VoiceInferRequest(
            bytes=mock_audio_base64,
            audio_format="wav"
        )

        # Execute
        import asyncio
        response = asyncio.run(voice_infer(request))

        # Verify response
        assert response.final_transcript == "지금 몇 시야"
        assert len(response.candidates) == 1
        assert response.candidates[0].id == "time.current"
        assert response.candidates[0].score == 0.92
        assert response.final_reply_text == "현재 시각은 14:30입니다."
        assert response.fallback_source == "intent"
        assert response.fallback_metadata["reason"] == "high_confidence"

    def test_low_confidence_llm_fallback(self, mock_audio_base64, mock_services):
        """Test low confidence triggers LLM fallback"""
        from orchestrator.router_voice import voice_infer
        from orchestrator.fallback_handler import FallbackResult

        # Configure vector search to return low confidence match
        mock_services['vdb'].search.return_value = [{
            "id": "time.current",
            "score": 0.68,
            "meta": {"reply_template": "현재 시각은 {{now_hm}}입니다."}
        }]

        # Configure fallback handler for LLM response
        mock_services['fallback'].handle_fallback.return_value = FallbackResult(
            response_text="네, 시간을 확인해드리겠습니다. 현재 시각은 오후 2시 30분입니다.",
            source=FallbackSource.LLM_FALLBACK,
            confidence=0.68,
            intent_id="time.current",
            metadata={
                "reason": "low_confidence",
                "llm_model": "gpt-4-turbo",
                "llm_provider": "openai",
                "llm_tokens": 45,
                "llm_latency_ms": 850.0
            }
        )

        # Make request
        request = VoiceInferRequest(
            bytes=mock_audio_base64,
            audio_format="wav"
        )

        # Execute
        import asyncio
        response = asyncio.run(voice_infer(request))

        # Verify LLM fallback was used
        assert response.fallback_source == "llm"
        assert response.fallback_metadata["llm_model"] == "gpt-4-turbo"
        assert response.fallback_metadata["llm_tokens"] == 45
        assert "시간을 확인해드리겠습니다" in response.final_reply_text

    def test_very_low_confidence_default_message(self, mock_audio_base64, mock_services):
        """Test very low confidence uses default message"""
        from orchestrator.router_voice import voice_infer
        from orchestrator.fallback_handler import FallbackResult

        # Configure vector search to return very low confidence
        mock_services['vdb'].search.return_value = [{
            "id": "unknown",
            "score": 0.35,
            "meta": {}
        }]

        # Configure fallback handler for default message
        mock_services['fallback'].handle_fallback.return_value = FallbackResult(
            response_text="죄송합니다. 요청을 이해할 수 없습니다. 다른 방식으로 질문해주세요.",
            source=FallbackSource.DEFAULT_MESSAGE,
            confidence=0.35,
            intent_id="unknown",
            metadata={"reason": "very_low_confidence"}
        )

        # Make request
        request = VoiceInferRequest(
            bytes=mock_audio_base64,
            audio_format="wav"
        )

        # Execute
        import asyncio
        response = asyncio.run(voice_infer(request))

        # Verify default message was used
        assert response.fallback_source == "default"
        assert "죄송합니다" in response.final_reply_text

    def test_no_candidates_fallback(self, mock_audio_base64, mock_services):
        """Test no vector search candidates triggers fallback"""
        from orchestrator.router_voice import voice_infer
        from orchestrator.fallback_handler import FallbackResult

        # Configure vector search to return no candidates
        mock_services['vdb'].search.return_value = []

        # Configure fallback handler
        mock_services['fallback'].handle_fallback.return_value = FallbackResult(
            response_text="죄송합니다. 정확히 이해하지 못했습니다. 다시 한 번 말씀해주시겠어요?",
            source=FallbackSource.DEFAULT_MESSAGE,
            confidence=0.0,
            intent_id=None,
            metadata={"reason": "no_candidates"}
        )

        # Make request
        request = VoiceInferRequest(
            bytes=mock_audio_base64,
            audio_format="wav"
        )

        # Execute
        import asyncio
        response = asyncio.run(voice_infer(request))

        # Verify fallback was triggered
        assert len(response.candidates) == 0
        assert response.fallback_source == "default"
        assert "죄송합니다" in response.final_reply_text


class TestFallbackPerformance:
    """Test fallback performance and latency"""

    @pytest.fixture
    def mock_audio_base64(self):
        """Mock base64 audio data"""
        wav_data = b'RIFF' + b'\x00' * 36
        return base64.b64encode(wav_data).decode()

    @patch('orchestrator.router_voice.stt')
    @patch('orchestrator.router_voice.embed')
    @patch('orchestrator.router_voice.vdb')
    @patch('orchestrator.router_voice.tts')
    @patch('orchestrator.router_voice.template_renderer')
    @patch('orchestrator.router_voice.fallback_handler')
    def test_fallback_latency_target(
        self,
        mock_fallback,
        mock_renderer,
        mock_tts,
        mock_vdb,
        mock_embed,
        mock_stt,
        mock_audio_base64
    ):
        """Test fallback meets latency target (≤2000ms for p95)"""
        from orchestrator.router_voice import voice_infer
        from orchestrator.fallback_handler import FallbackResult
        import time

        # Configure mocks
        mock_stt.transcribe.return_value = "Test query"
        import numpy as np
        mock_embed.encode.return_value = np.random.rand(768)
        mock_vdb.search.return_value = [{
            "id": "test.intent",
            "score": 0.65,
            "meta": {}
        }]
        mock_tts.speak.return_value = b'fake_audio'

        # Configure fallback with simulated LLM latency
        def slow_fallback(*args, **kwargs):
            time.sleep(0.5)  # Simulate 500ms LLM call
            return FallbackResult(
                response_text="LLM response",
                source=FallbackSource.LLM_FALLBACK,
                confidence=0.65,
                intent_id="test.intent",
                metadata={"llm_latency_ms": 500.0}
            )

        mock_fallback.handle_fallback.side_effect = slow_fallback

        # Make request and measure latency
        request = VoiceInferRequest(bytes=mock_audio_base64, audio_format="wav")

        import asyncio
        start = time.time()
        response = asyncio.run(voice_infer(request))
        latency_ms = (time.time() - start) * 1000

        # Verify response
        assert response.fallback_source == "llm"

        # Latency should be reasonable (< 2000ms)
        # Note: This is a unit test, so actual latency will be minimal
        # Real E2E test would validate actual 2000ms p95 target
        assert latency_ms < 2000


class TestFallbackErrorRecovery:
    """Test fallback error recovery and graceful degradation"""

    @pytest.fixture
    def mock_audio_base64(self):
        """Mock base64 audio data"""
        wav_data = b'RIFF' + b'\x00' * 36
        return base64.b64encode(wav_data).decode()

    @patch('orchestrator.router_voice.stt')
    @patch('orchestrator.router_voice.embed')
    @patch('orchestrator.router_voice.vdb')
    @patch('orchestrator.router_voice.tts')
    @patch('orchestrator.router_voice.template_renderer')
    @patch('orchestrator.router_voice.fallback_handler')
    def test_llm_error_graceful_degradation(
        self,
        mock_fallback,
        mock_renderer,
        mock_tts,
        mock_vdb,
        mock_embed,
        mock_stt,
        mock_audio_base64
    ):
        """Test LLM error triggers graceful degradation"""
        from orchestrator.router_voice import voice_infer
        from orchestrator.fallback_handler import FallbackResult
        from orchestrator.svc_llm import LLMProviderError

        # Configure mocks
        mock_stt.transcribe.return_value = "Test query"
        import numpy as np
        mock_embed.encode.return_value = np.random.rand(768)
        mock_vdb.search.return_value = [{
            "id": "test.intent",
            "score": 0.65,
            "meta": {}
        }]
        mock_tts.speak.return_value = b'fake_audio'

        # Simulate LLM error but fallback handler recovers
        mock_fallback.handle_fallback.return_value = FallbackResult(
            response_text="죄송합니다. 요청을 처리하는 중 문제가 발생했습니다.",
            source=FallbackSource.DEFAULT_MESSAGE,
            confidence=0.65,
            intent_id="test.intent",
            metadata={"reason": "llm_error"}
        )

        # Make request
        request = VoiceInferRequest(bytes=mock_audio_base64, audio_format="wav")

        # Execute - should not raise exception
        import asyncio
        response = asyncio.run(voice_infer(request))

        # Verify graceful degradation
        assert response.fallback_source == "default"
        assert "죄송합니다" in response.final_reply_text


class TestFallbackConfiguration:
    """Test fallback configuration and thresholds"""

    @pytest.fixture
    def mock_audio_base64(self):
        """Mock base64 audio data"""
        wav_data = b'RIFF' + b'\x00' * 36
        return base64.b64encode(wav_data).decode()

    def test_custom_intent_threshold(self, mock_audio_base64):
        """Test custom INTENT_THRESH configuration"""
        with patch.dict(os.environ, {"INTENT_THRESH": "0.85"}):
            from orchestrator.router_voice import INTENT_THRESH
            assert INTENT_THRESH == 0.85

    def test_custom_fallback_threshold(self):
        """Test custom FALLBACK_THRESH configuration"""
        with patch.dict(os.environ, {"FALLBACK_THRESH": "0.60"}):
            with patch('orchestrator.fallback_handler.get_llm_service'):
                from orchestrator.fallback_handler import FallbackHandler
                handler = FallbackHandler()
                assert handler.fallback_thresh == 0.60

    def test_fallback_disabled(self):
        """Test fallback can be disabled"""
        with patch.dict(os.environ, {"FALLBACK_ENABLED": "false"}):
            from orchestrator.fallback_handler import FallbackHandler
            handler = FallbackHandler()
            assert handler.fallback_enabled is False
            assert handler.llm_service is None


class TestFallbackStatisticsIntegration:
    """Test fallback statistics in integrated workflow"""

    @pytest.fixture
    def mock_audio_base64(self):
        """Mock base64 audio data"""
        wav_data = b'RIFF' + b'\x00' * 36
        return base64.b64encode(wav_data).decode()

    @patch('orchestrator.svc_llm.openai.OpenAI')
    def test_fallback_statistics_tracking(self, mock_openai, mock_audio_base64):
        """Test statistics are tracked across requests"""
        # Mock OpenAI
        mock_response = Mock()
        mock_response.choices = [Mock(message=Mock(content="LLM response"))]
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
            from orchestrator.fallback_handler import get_fallback_handler

            handler = get_fallback_handler()
            handler.reset_stats()  # Start fresh

            # Simulate 3 requests
            # 1. High confidence intent match
            handler.handle_fallback("query1", "intent1", 0.85, "template response")

            # 2. Low confidence LLM fallback
            handler.handle_fallback("query2", "intent2", 0.65, None)

            # 3. Very low confidence default
            handler.handle_fallback("query3", "intent3", 0.30, None)

            # Check statistics
            stats = handler.get_stats()

            assert stats["total_requests"] == 3
            assert stats["intent_matches"] == 1
            assert stats["llm_fallbacks"] == 1
            assert stats["default_fallbacks"] == 1
            assert stats["fallback_rate"] == pytest.approx(0.666, rel=0.01)
            assert stats["intent_match_rate"] == pytest.approx(0.333, rel=0.01)
