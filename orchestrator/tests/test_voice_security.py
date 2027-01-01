"""Authentication and transcript-free JSON logging for the voice endpoint."""

import base64
import json
import logging
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from orchestrator import router_voice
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


def test_voice_unreachable_uses_default_reply_with_fake_transport(monkeypatch):
    monkeypatch.delenv("VOICE_API_KEYS", raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    stt, embed, vdb, _, tts = _stub_pipeline("질문")
    vdb.search.return_value = [{"id": "unknown", "score": 0.6, "meta": {}}]
    service = LLMService(provider="ollama")
    with patch("orchestrator.fallback_handler.get_llm_service", return_value=service):
        fallback = FallbackHandler()
    client = TestClient(app)
    original = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda timeout: original(
        transport=httpx.MockTransport(lambda request: (_ for _ in ()).throw(
            httpx.ConnectError("refused"))), timeout=timeout))
    with patch("orchestrator.router_voice.stt", stt), \
         patch("orchestrator.router_voice.embed", embed), \
         patch("orchestrator.router_voice.vdb", vdb), \
         patch("orchestrator.router_voice.fallback_handler", fallback), \
         patch("orchestrator.router_voice.tts", tts):
        reply = client.post("/voice/infer", json=PAYLOAD)
    assert reply.status_code == 200
    assert reply.json()["final_reply_text"] == fallback._get_default_message(0.6)
    assert reply.json()["fallback_source"] == "default"
    assert fallback.get_stats()["llm_errors"] == 1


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


KEY_A, KEY_B = "voice-test-a", "voice-test-b"
UTTERANCE = "엄마한테 비밀번호 사칠이구라고 전해줘"


@pytest.fixture
def voice(monkeypatch):
    """Stub services with the real fallback handler and LLM service; `voice.ollama` answers its requests."""
    monkeypatch.delenv("VOICE_API_KEYS", raising=False)
    for name, value in (("INTENT_THRESH", "0.75"), ("FALLBACK_THRESH", "0.50"),
                        ("FALLBACK_ENABLED", "true"), ("LLM_BASE_URL", "http://ollama.invalid")):
        monkeypatch.setenv(name, value)
    stt, embed, vdb, _, tts = _stub_pipeline(UTTERANCE)
    # Between the two thresholds, so the LLM is asked.
    vdb.search.return_value = [{"id": "intent_unknown", "score": 0.6, "meta": {}}]
    llm = LLMService(provider="ollama")
    with patch("orchestrator.fallback_handler.get_llm_service", return_value=llm):
        fallback = FallbackHandler()
    services = {"stt": stt, "embed": embed, "vdb": vdb, "tts": tts, "fallback_handler": fallback}
    for name, service in services.items():
        monkeypatch.setattr(router_voice, name, service)
    with patch("httpx.HTTPTransport.handle_request") as ollama, TestClient(app) as client:
        yield SimpleNamespace(client=client, ollama=ollama, **services)


@pytest.fixture
def log_records(voice):
    """Every record of every logger, in the JSON form the app writes."""
    records = []

    class Collect(logging.Handler):
        def emit(self, record):
            records.append(json.loads(StructuredFormatter().format(record)))

    handler, root = Collect(), logging.getLogger()
    level = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    yield records
    root.removeHandler(handler)
    root.setLevel(level)


def assert_no_utterance(records):
    assert records
    text = json.dumps(records, ensure_ascii=False)
    for word in UTTERANCE.split():
        assert word not in text


@pytest.mark.parametrize("header", [
    "", "Bearer", "Bearer ", KEY_A, f"Basic {KEY_A}", f"Bearer {KEY_A}x", f"Bearer {KEY_A[:-1]}",
    f"Bearer {KEY_A}, {KEY_B}", f"Bearer {KEY_A},{KEY_B}", "Bearer \u00e9".encode("latin-1"),
])
def test_bad_authorization_headers_are_rejected(voice, monkeypatch, header):
    monkeypatch.setenv("VOICE_API_KEYS", f"{KEY_A},{KEY_B}")
    response = voice.client.post("/voice/infer", json=PAYLOAD, headers={"Authorization": header})
    assert response.status_code == 401
    assert response.json() == {"detail": "Unauthorized"}
    assert response.headers["WWW-Authenticate"] == "Bearer"
    voice.stt.transcribe.assert_not_called()


def test_edge_key_does_not_open_the_voice_endpoint(voice, monkeypatch):
    monkeypatch.setenv("VOICE_API_KEYS", KEY_A)
    monkeypatch.setenv("EDGE_API_KEYS", KEY_B)
    response = voice.client.post(
        "/voice/infer", json=PAYLOAD, headers={"Authorization": f"Bearer {KEY_B}"})
    assert response.status_code == 401


@pytest.mark.parametrize("service, method", [
    ("stt", "transcribe"), ("embed", "encode"), ("vdb", "search"), ("tts", "speak"),
])
def test_failed_step_reveals_only_the_exception_type(voice, log_records, service, method):
    voice.ollama.return_value = httpx.Response(200, json={"message": {"content": "네"}})
    getattr(getattr(voice, service), method).side_effect = ValueError(f"bad input: {UTTERANCE}")
    response = voice.client.post("/voice/infer", json=PAYLOAD)
    assert response.status_code == 500
    assert response.json() == {"detail": "Voice inference failed"}
    failed = next(r for r in log_records if r["message"] == "Pipeline failed with exception")
    assert failed["error_type"] == "ValueError"
    assert_no_utterance(log_records)


def _http_error(status):
    """An error response whose body echoes the utterance."""
    return {"return_value": httpx.Response(status, text=UTTERANCE)}


@pytest.mark.parametrize("ollama, logged", [
    (_http_error(404), "LLMProviderError, HTTPStatusError, HTTP 404"),
    (_http_error(429), "LLMRateLimitError, HTTPStatusError, HTTP 429"),
    ({"side_effect": httpx.ConnectError(UTTERANCE)}, "LLMUnreachableError, ConnectError"),
    ({"side_effect": httpx.ReadTimeout(UTTERANCE)}, "LLMTimeoutError, ReadTimeout"),
])
def test_llm_error_logs_cause_and_status_only(voice, log_records, ollama, logged):
    voice.ollama.configure_mock(**ollama)
    response = voice.client.post("/voice/infer", json=PAYLOAD)
    assert response.status_code == 200
    assert response.json()["fallback_source"] == "default"
    failed = [r["message"] for r in log_records if r["message"].startswith("LLM generation failed")]
    assert len(failed) == 1
    assert failed[0].endswith(f"ms: {logged}")
    assert_no_utterance(log_records)


def test_backoff_logs_cause_and_status_only(voice, log_records):
    voice.ollama.configure_mock(**_http_error(503))
    voice.fallback_handler.llm_service.backoff(UTTERANCE)
    assert "LLM backoff failed: LLMUnreachableError, HTTPStatusError, HTTP 503" in [
        r["message"] for r in log_records]
    assert_no_utterance(log_records)
