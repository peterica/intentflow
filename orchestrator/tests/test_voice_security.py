"""Authentication and transcript-free JSON logging for the voice endpoint."""

import base64
import json
import logging
from io import StringIO
from unittest.mock import patch

from fastapi.testclient import TestClient

from orchestrator.app import app
from orchestrator.fallback_handler import FallbackHandler, FallbackResult, FallbackSource
from orchestrator.log_system.structured_logger import StructuredFormatter
from orchestrator.svc_llm import LLMResponse, LLMService


PAYLOAD = {"bytes": base64.b64encode(b"stub audio").decode(), "audio_format": "wav"}


def _stub_pipeline(transcript):
    from unittest.mock import Mock

    stt = Mock()
    stt.transcribe.return_value = transcript
    embed = Mock()
    embed.encode.return_value = [0.1, 0.2]
    vdb = Mock()
    vdb.search.return_value = [{
        "id": "intent_time_now", "score": 0.95,
        "meta": {"reply_template": "Time reply"},
    }]
    fallback = Mock()
    fallback.handle_fallback.return_value = FallbackResult(
        response_text="Time reply", source=FallbackSource.INTENT_MATCH,
        confidence=0.95, intent_id="intent_time_now", metadata={},
    )
    tts = Mock()
    tts.speak.return_value = b"stub output"
    return stt, embed, vdb, fallback, tts


def test_voice_bearer_optional_and_configured(monkeypatch):
    stt, embed, vdb, fallback, tts = _stub_pipeline("private transcript")
    with patch("orchestrator.router_voice.stt", stt), \
         patch("orchestrator.router_voice.embed", embed), \
         patch("orchestrator.router_voice.vdb", vdb), \
         patch("orchestrator.router_voice.fallback_handler", fallback), \
         patch("orchestrator.router_voice.tts", tts):
        client = TestClient(app)
        monkeypatch.delenv("VOICE_API_KEYS", raising=False)
        assert client.post("/voice/infer", json=PAYLOAD).status_code == 200
        monkeypatch.setenv("VOICE_API_KEYS", "")
        assert client.post("/voice/infer", json=PAYLOAD).status_code == 200

        monkeypatch.setenv("VOICE_API_KEYS", "voice-test-a, voice-test-b")
        assert client.post("/voice/infer", json=PAYLOAD).status_code == 401
        assert client.post("/voice/infer", json=PAYLOAD, headers={
            "Authorization": "Bearer wrong-test-key",
        }).status_code == 401
        response = client.post("/voice/infer", json=PAYLOAD, headers={
            "Authorization": "Bearer voice-test-b",
        })
        assert response.status_code == 200
        assert response.json()["final_transcript"] == "private transcript"
        assert stt.transcribe.call_count == 3


def test_configured_but_empty_key_list_fails_closed(monkeypatch):
    monkeypatch.setenv("VOICE_API_KEYS", " , , ")
    response = TestClient(app).post("/voice/infer", json={})
    assert response.status_code == 401


def test_missing_bearer_rejected_before_malformed_body(monkeypatch):
    monkeypatch.setenv("VOICE_API_KEYS", "voice-test-a")
    client = TestClient(app)
    missing = client.post("/voice/infer", content=b"{")
    wrong = client.post("/voice/infer", content=b"{", headers={
        "Authorization": "Bearer wrong-test-key",
    })
    matched = client.post("/voice/infer", content=b"{", headers={
        "Authorization": "Bearer voice-test-a",
    })
    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert matched.status_code == 422


def test_voice_401_has_bearer_challenge(monkeypatch):
    monkeypatch.setenv("VOICE_API_KEYS", "voice-test-a")
    response = TestClient(app).post("/voice/infer", json=PAYLOAD)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_transcript_absent_from_json_logs_and_error(monkeypatch):
    sentinel = "private utterance sentinel 44"
    monkeypatch.delenv("VOICE_API_KEYS", raising=False)
    stt, embed, vdb, fallback, tts = _stub_pipeline(sentinel)
    output = StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(StructuredFormatter())
    root = logging.getLogger()
    root.addHandler(handler)
    try:
        with patch("orchestrator.router_voice.stt", stt), \
             patch("orchestrator.router_voice.embed", embed), \
             patch("orchestrator.router_voice.vdb", vdb), \
             patch("orchestrator.router_voice.fallback_handler", fallback), \
             patch("orchestrator.router_voice.tts", tts):
            client = TestClient(app)
            assert client.post("/voice/infer", json=PAYLOAD).status_code == 200
            stt.transcribe.side_effect = ValueError(sentinel)
            failure = client.post("/voice/infer", json=PAYLOAD)
            assert failure.status_code == 500
            assert sentinel not in failure.text

        with patch("orchestrator.fallback_handler.get_llm_service") as service:
            service.return_value.generate_response.return_value = LLMResponse(
                text="stub", model="stub", tokens_used=1,
                latency_ms=1, provider="stub",
            )
            FallbackHandler().handle_fallback(sentinel, "intent", 0.6)

        llm = LLMService(provider="ollama")
        llm._cache[llm._cache_key(sentinel, None)] = LLMResponse(
            text="cached", model="stub", tokens_used=1,
            latency_ms=1, provider="stub",
        )
        llm.generate_response(sentinel)
    finally:
        root.removeHandler(handler)

    records = [json.loads(line) for line in output.getvalue().splitlines()]
    assert records
    assert any(record.get("message") == "STT completed" for record in records)
    assert any("Attempting LLM fallback" in record.get("message", "") for record in records)
    assert any("LLM cache hit" in record.get("message", "") for record in records)
    assert sentinel not in output.getvalue()
