"""
E2E Tests for Voice Inference Pipeline - B6 Orchestrate API

Tests the complete voice inference workflow:
STT → Embedding → Vector Search → Template Render → TTS

Test Coverage:
- Full pipeline integration
- Error handling (empty audio, no speech)
- Intent matching with threshold
- LLM fallback for low confidence
- Template rendering
- Performance targets (p95 < 1500ms)
"""

import pytest
import base64
import time
import os
from unittest.mock import Mock, patch, MagicMock
import numpy as np

from orchestrator.router_voice import voice_infer
from orchestrator.schema import VoiceInferRequest, VoiceInferResponse
from orchestrator.fallback_handler import FallbackHandler
from orchestrator.svc_llm import LLMProviderError, LLMResponse

LLM_REPLY = "죄송합니다. 다시 말씀해 주시겠어요?"


def llm_response(text):
    return LLMResponse(text=text, model="stub", tokens_used=1, latency_ms=1.0, provider="stub")


@pytest.fixture
def mock_audio_base64():
    """Mock base64-encoded audio for testing"""
    # Create dummy audio bytes
    dummy_audio = b'\x00' * 1024
    return base64.b64encode(dummy_audio).decode()


@pytest.fixture
def mock_services(monkeypatch):
    """Mock all services for isolated testing; the fallback decision itself is real"""
    for name, value in (("INTENT_THRESH", "0.75"), ("FALLBACK_THRESH", "0.50"),
                        ("FALLBACK_ENABLED", "true")):
        monkeypatch.setenv(name, value)
    monkeypatch.setattr("orchestrator.router_voice.INTENT_THRESH", 0.75)
    mock_llm = Mock()
    mock_llm.generate_response.return_value = llm_response(LLM_REPLY)
    with patch("orchestrator.fallback_handler.get_llm_service", return_value=mock_llm):
        monkeypatch.setattr("orchestrator.router_voice.fallback_handler", FallbackHandler())

    with patch('orchestrator.router_voice.stt') as mock_stt, \
         patch('orchestrator.router_voice.embed') as mock_embed, \
         patch('orchestrator.router_voice.vdb') as mock_vdb, \
         patch('orchestrator.router_voice.tts') as mock_tts, \
         patch('orchestrator.router_voice.template_renderer') as mock_template:

        # Configure STT mock
        mock_stt.transcribe.return_value = "지금 몇 시야"

        # Configure Embedding mock
        mock_vec = np.random.rand(768).astype(np.float32)
        mock_embed.encode.return_value = mock_vec

        # Configure Vector Search mock
        mock_vdb.search.return_value = [
            {
                "id": "intent_time_now",
                "score": 0.92,
                "meta": {
                    "reply_template": "현재 시각은 {{now_hm}}입니다.",
                    "utterances": ["지금 몇 시야", "몇 시에요"]
                }
            }
        ]

        # Configure Template Renderer mock
        mock_template.render.return_value = "현재 시각은 14:30입니다."

        # Configure TTS mock
        mock_audio_output = b'\x00' * 2048
        mock_tts.speak.return_value = mock_audio_output

        yield {
            'stt': mock_stt,
            'embed': mock_embed,
            'vdb': mock_vdb,
            'llm': mock_llm,
            'tts': mock_tts,
            'template': mock_template
        }


class TestVoiceInferE2E:
    """E2E tests for complete voice inference pipeline"""

    @pytest.mark.asyncio
    async def test_full_pipeline_success(self, mock_audio_base64, mock_services):
        """Test complete pipeline with successful intent match"""
        # Arrange
        request = VoiceInferRequest(
            bytes=mock_audio_base64,
            audio_format="wav",
            top_k=5
        )

        # Act
        response = await voice_infer(request)

        # Assert - Pipeline steps executed
        mock_services['stt'].transcribe.assert_called_once()
        mock_services['embed'].encode.assert_called_once_with("지금 몇 시야")
        mock_services['vdb'].search.assert_called_once()
        # A registered utterance is found by its text (issue #57).
        assert mock_services['vdb'].search.call_args.kwargs['text'] == "지금 몇 시야"
        mock_services['template'].render.assert_called_once_with(
            "현재 시각은 {{now_hm}}입니다."
        )
        mock_services['tts'].speak.assert_called_once_with("현재 시각은 14:30입니다.")

        # Assert - Response structure
        assert isinstance(response, VoiceInferResponse)
        assert response.final_transcript == "지금 몇 시야"
        assert len(response.candidates) == 1
        assert response.candidates[0].id == "intent_time_now"
        assert response.candidates[0].score == 0.92
        assert response.final_reply_text == "현재 시각은 14:30입니다."
        assert len(response.tts_audio_b64) > 0

        # LLM should not be called for high confidence match
        mock_services['llm'].generate_response.assert_not_called()
        assert response.fallback_source == "intent"

    @pytest.mark.asyncio
    async def test_low_confidence_llm_fallback(self, mock_audio_base64, mock_services):
        """Test LLM fallback when intent confidence is below threshold"""
        # Arrange - Low confidence match
        mock_services['vdb'].search.return_value = [
            {
                "id": "intent_unknown",
                "score": 0.65,  # Between FALLBACK_THRESH (0.50) and INTENT_THRESH (0.75)
                "meta": {"reply_template": "템플릿"}
            }
        ]

        request = VoiceInferRequest(bytes=mock_audio_base64)

        # Act
        response = await voice_infer(request)

        # Assert - LLM fallback used
        mock_services['llm'].generate_response.assert_called_once()
        assert mock_services['llm'].generate_response.call_args.args == ("지금 몇 시야",)
        mock_services['template'].render.assert_not_called()
        assert response.fallback_source == "llm"
        assert response.final_reply_text == LLM_REPLY

    @pytest.mark.asyncio
    async def test_no_intent_candidates(self, mock_audio_base64, mock_services):
        """No candidate counts as confidence 0, which is too low for the LLM"""
        # Arrange
        mock_services['vdb'].search.return_value = []

        request = VoiceInferRequest(bytes=mock_audio_base64)

        # Act
        response = await voice_infer(request)

        # Assert
        mock_services['llm'].generate_response.assert_not_called()
        assert len(response.candidates) == 0
        assert response.fallback_source == "default"
        assert "이해할 수 없습니다" in response.final_reply_text

    @pytest.mark.asyncio
    async def test_empty_speech_error(self, mock_audio_base64, mock_services):
        """Test error handling for empty/silent audio"""
        # Arrange
        mock_services['stt'].transcribe.return_value = ""

        request = VoiceInferRequest(bytes=mock_audio_base64)

        # Act & Assert
        with pytest.raises(Exception) as exc_info:
            response = await voice_infer(request)

        assert "No speech detected" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_missing_template_llm_fallback(self, mock_audio_base64, mock_services):
        """Test LLM fallback when intent has no template"""
        # Arrange - High confidence but no template
        mock_services['vdb'].search.return_value = [
            {
                "id": "intent_no_template",
                "score": 0.95,
                "meta": {
                    "reply_template": "",  # Empty template
                    "utterances": ["테스트"]
                }
            }
        ]

        request = VoiceInferRequest(bytes=mock_audio_base64)

        # Act
        response = await voice_infer(request)

        # Assert - Falls back to LLM
        mock_services['llm'].generate_response.assert_called_once()
        mock_services['template'].render.assert_not_called()
        assert response.fallback_source == "llm"
        assert response.final_reply_text == LLM_REPLY

    @pytest.mark.asyncio
    async def test_custom_topk_parameter(self, mock_audio_base64, mock_services):
        """Test custom top_k parameter is passed to vector search"""
        # Arrange
        request = VoiceInferRequest(
            bytes=mock_audio_base64,
            top_k=10
        )

        # Act
        await voice_infer(request)

        # Assert - top_k=10 passed to search
        call_args = mock_services['vdb'].search.call_args
        assert call_args[1]['top_k'] == 10

    @pytest.mark.asyncio
    async def test_pipeline_performance(self, mock_audio_base64, mock_services):
        """Test pipeline performance (target: p95 < 1500ms)"""
        # Note: This is a mock test - real performance testing requires actual services
        # Arrange
        request = VoiceInferRequest(bytes=mock_audio_base64)

        # Act
        start_time = time.time()
        await voice_infer(request)
        elapsed = (time.time() - start_time) * 1000  # Convert to ms

        # Assert - Should be very fast with mocks
        assert elapsed < 100  # Mocked version should be < 100ms
        # Real implementation target: p95 < 1500ms

    @pytest.mark.asyncio
    async def test_multiple_candidates_returned(self, mock_audio_base64, mock_services):
        """Test handling of multiple intent candidates"""
        # Arrange
        mock_services['vdb'].search.return_value = [
            {
                "id": "intent_1",
                "score": 0.92,
                "meta": {"reply_template": "템플릿 1"}
            },
            {
                "id": "intent_2",
                "score": 0.78,
                "meta": {"reply_template": "템플릿 2"}
            },
            {
                "id": "intent_3",
                "score": 0.65,
                "meta": {"reply_template": "템플릿 3"}
            }
        ]

        request = VoiceInferRequest(bytes=mock_audio_base64, top_k=3)

        # Act
        response = await voice_infer(request)

        # Assert
        assert len(response.candidates) == 3
        assert response.candidates[0].score == 0.92
        assert response.candidates[1].score == 0.78
        assert response.candidates[2].score == 0.65
        # Should use top candidate for reply
        assert response.candidates[0].id == "intent_1"

    @pytest.mark.asyncio
    async def test_base64_audio_encoding(self, mock_audio_base64, mock_services):
        """Test base64 decoding/encoding of audio"""
        # Arrange
        request = VoiceInferRequest(bytes=mock_audio_base64)

        # Act
        response = await voice_infer(request)

        # Assert - Can decode response audio
        decoded_audio = base64.b64decode(response.tts_audio_b64)
        assert len(decoded_audio) > 0
        assert isinstance(decoded_audio, bytes)

    @pytest.mark.asyncio
    async def test_error_handling_stt_failure(self, mock_audio_base64, mock_services):
        """Test error handling when STT fails"""
        # Arrange
        mock_services['stt'].transcribe.side_effect = Exception("STT model error")

        request = VoiceInferRequest(bytes=mock_audio_base64)

        # Act & Assert
        with pytest.raises(Exception) as exc_info:
            await voice_infer(request)

        assert "Voice inference failed" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_error_handling_tts_failure(self, mock_audio_base64, mock_services):
        """Test error handling when TTS fails"""
        # Arrange
        mock_services['tts'].speak.side_effect = Exception("TTS synthesis error")

        request = VoiceInferRequest(bytes=mock_audio_base64)

        # Act & Assert
        with pytest.raises(Exception) as exc_info:
            await voice_infer(request)

        assert "Voice inference failed" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_default_fallback_message(self, mock_audio_base64, mock_services):
        """The matched intent has no template and the LLM fails"""
        mock_services['vdb'].search.return_value = [
            {"id": "intent_no_template", "score": 0.95, "meta": {}}
        ]
        mock_services['llm'].generate_response.side_effect = LLMProviderError("down")

        response = await voice_infer(VoiceInferRequest(bytes=mock_audio_base64))

        mock_services['llm'].generate_response.assert_called_once()
        assert response.fallback_source == "default"
        assert "다시 한 번 말씀해주시겠어요" in response.final_reply_text

    @pytest.mark.asyncio
    async def test_empty_reply_uses_default_text(self, mock_audio_base64, mock_services):
        """Test the router's own message when the fallback returns no text"""
        mock_services['vdb'].search.return_value = [
            {"id": "intent_unknown", "score": 0.65, "meta": {}}
        ]
        mock_services['llm'].generate_response.return_value = llm_response("")

        request = VoiceInferRequest(bytes=mock_audio_base64)

        # Act
        response = await voice_infer(request)

        # Assert - Default message used
        assert response.final_reply_text == "죄송합니다. 응답을 생성할 수 없습니다."


class TestVoiceInferIntegration:
    """Integration tests with real component interactions (mocked dependencies only)"""

    @pytest.mark.asyncio
    async def test_threshold_boundary_conditions(self, mock_audio_base64, mock_services):
        """Test behavior at threshold boundaries"""
        # Test cases: exactly at threshold, just above, just below
        test_cases = [
            (0.75, True),   # Exactly at threshold
            (0.751, True),  # Just above
            (0.749, False)  # Just below
        ]

        for score, should_use_template in test_cases:
            # Arrange
            mock_services['vdb'].search.return_value = [
                {"id": "intent_test", "score": score, "meta": {"reply_template": "템플릿"}}
            ]
            mock_services['llm'].generate_response.reset_mock()
            mock_services['template'].render.reset_mock()

            request = VoiceInferRequest(bytes=mock_audio_base64)

            # Act
            response = await voice_infer(request)

            # Assert
            if should_use_template:
                mock_services['template'].render.assert_called_once()
                mock_services['llm'].generate_response.assert_not_called()
                assert response.fallback_source == "intent"
            else:
                mock_services['template'].render.assert_not_called()
                mock_services['llm'].generate_response.assert_called_once()
                assert response.fallback_source == "llm"

    @pytest.mark.asyncio
    async def test_different_audio_formats(self, mock_services):
        """Test support for different audio formats"""
        audio_formats = ["wav", "mp3", "ogg"]

        for fmt in audio_formats:
            # Arrange
            dummy_audio = b'\x00' * 1024
            audio_b64 = base64.b64encode(dummy_audio).decode()
            request = VoiceInferRequest(bytes=audio_b64, audio_format=fmt)

            mock_services['stt'].transcribe.reset_mock()

            # Act
            await voice_infer(request)

            # Assert
            call_args = mock_services['stt'].transcribe.call_args
            assert call_args[1]['fmt'] == fmt


# Performance benchmark (informational, requires real services)
class TestVoiceInferPerformance:
    """Performance tests (informational with mocks)"""

    @pytest.mark.asyncio
    async def test_pipeline_latency_target(self, mock_audio_base64, mock_services):
        """
        Test pipeline latency target: p95 < 1500ms

        Note: This test uses mocks so latency will be artificial.
        Real performance testing requires:
        - Real Whisper model (target: <800ms)
        - Real embedding model (target: <300ms)
        - Real vector search (target: <100ms)
        - Real template render (target: <10ms)
        - Real TTS synthesis (target: <1000ms)
        Total target: <2210ms, aiming for p95 <1500ms with optimization
        """
        request = VoiceInferRequest(bytes=mock_audio_base64)
        latencies = []

        # Run multiple iterations
        for _ in range(10):
            start = time.time()
            await voice_infer(request)
            latency = (time.time() - start) * 1000
            latencies.append(latency)

        # Calculate p95
        p95_latency = sorted(latencies)[int(len(latencies) * 0.95)]

        # With mocks, should be very fast
        assert p95_latency < 100

        # Informational output for real testing
        print(f"\nMocked pipeline p95 latency: {p95_latency:.2f}ms")
        print(f"Real pipeline target: p95 < 1500ms")
