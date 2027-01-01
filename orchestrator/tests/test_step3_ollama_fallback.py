"""Step 3 Ollama failure handling, with an in-process HTTP transport only."""

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from orchestrator.svc_llm import (
    LLMCircuitOpenError, LLMService, LLMTimeoutError, LLMUnreachableError,
)
from scripts.preflight_v1 import FAIL, PASS, check_llm


@pytest.fixture
def fake_client(monkeypatch):
    original = httpx.Client
    calls = []
    answers = []

    def handle(request):
        calls.append(json.loads(request.content))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            return answer(request)
        return answer

    monkeypatch.setattr(httpx, "Client", lambda timeout: original(
        transport=httpx.MockTransport(handle), timeout=timeout))
    return calls, answers


def response():
    return httpx.Response(200, json={"message": {"content": "답"}})


@pytest.fixture(autouse=True)
def optional_settings(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    for name in ("LLM_CONNECT_TIMEOUT", "LLM_BREAKER_FAILURES", "LLM_BREAKER_COOLDOWN_S",
                 "LLM_KEEP_ALIVE"):
        monkeypatch.delenv(name, raising=False)


def test_unset_options_preserve_payload_and_timeout(fake_client, monkeypatch):
    calls, answers = fake_client
    answers.append(response())
    service = LLMService()
    assert service.connect_timeout is None and service.breaker_failures == 0
    assert service.generate_response("질문", timeout=0.7, use_cache=False).text == "답"
    assert "keep_alive" not in calls[0]
    monkeypatch.setenv("LLM_CONNECT_TIMEOUT", "0.3")
    monkeypatch.setenv("LLM_KEEP_ALIVE", "30m")
    answers.append(response())
    service = LLMService()
    service.generate_response("질문", timeout=0.2, use_cache=False)
    assert calls[-1]["keep_alive"] == "30m"


@pytest.mark.parametrize("error,reason", [
    (httpx.ConnectError("refused"), "connect_refused"),
    (httpx.ConnectTimeout("late"), "connect_timeout"),
    (httpx.Response(503), "http_5xx"),
])
def test_connection_failures_open_and_skip(fake_client, monkeypatch, error, reason):
    calls, answers = fake_client
    monkeypatch.setenv("LLM_BREAKER_FAILURES", "2")
    service = LLMService()
    answers.extend([error, error])
    for _ in range(2):
        with pytest.raises(LLMUnreachableError) as caught:
            service.generate_response("질문", use_cache=False)
        assert caught.value.reason == reason
    assert service.circuit_open()
    with pytest.raises(LLMCircuitOpenError):
        service.generate_response("질문", use_cache=False)
    assert len(calls) == 2


def test_half_open_allows_one_trial_and_closes_on_success(fake_client, monkeypatch):
    calls, answers = fake_client
    monkeypatch.setenv("LLM_BREAKER_FAILURES", "1")
    service = LLMService()
    answers.append(httpx.ConnectError("refused"))
    with pytest.raises(LLMUnreachableError):
        service.generate_response("질문", use_cache=False)
    service._open_until = time.monotonic() - 1
    entered = threading.Event()
    release = threading.Event()

    def slow_response(request):
        entered.set()
        assert release.wait(2)
        return response()

    answers.append(slow_response)
    # The transport fixture accepts a callable answer for this synchronized trial.
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(service.generate_response, "질문", use_cache=False)
        assert entered.wait(2)
        with pytest.raises(LLMCircuitOpenError):
            service.generate_response("질문", use_cache=False)
        release.set()
        assert future.result().text == "답"
    assert not service.circuit_open()
    answers.append(response())
    assert service.generate_response("질문", use_cache=False).text == "답"
    assert len(calls) == 3


def test_read_timeout_does_not_open_breaker(fake_client, monkeypatch):
    _, answers = fake_client
    monkeypatch.setenv("LLM_BREAKER_FAILURES", "1")
    service = LLMService()
    answers.extend([httpx.ReadTimeout("slow"), response()])
    with pytest.raises(LLMTimeoutError):
        service.generate_response("질문", use_cache=False)
    assert not service.circuit_open()
    assert service.generate_response("질문", use_cache=False).text == "답"


def test_failed_half_open_trial_reopens(fake_client, monkeypatch):
    calls, answers = fake_client
    monkeypatch.setenv("LLM_BREAKER_FAILURES", "1")
    service = LLMService()
    answers.extend([httpx.ConnectError("refused"), httpx.ConnectTimeout("late")])
    with pytest.raises(LLMUnreachableError):
        service.generate_response("질문", use_cache=False)
    service._open_until = time.monotonic() - 1
    with pytest.raises(LLMUnreachableError):
        service.generate_response("질문", use_cache=False)
    assert service.circuit_open()
    with pytest.raises(LLMCircuitOpenError):
        service.generate_response("질문", use_cache=False)
    assert len(calls) == 2


def test_connect_timeout_is_capped_by_total(monkeypatch):
    original = httpx.Client
    timeouts = []

    def client(timeout):
        timeouts.append(timeout)
        return original(transport=httpx.MockTransport(lambda request: response()), timeout=timeout)

    monkeypatch.setattr(httpx, "Client", client)
    monkeypatch.setenv("LLM_CONNECT_TIMEOUT", "5")
    LLMService().generate_response("질문", timeout=0.2, use_cache=False)
    assert isinstance(timeouts[0], httpx.Timeout)
    assert timeouts[0].connect == 0.2


def test_failure_logs_hide_target_and_utterance(fake_client, monkeypatch, caplog):
    _, answers = fake_client
    monkeypatch.setenv("LLM_BASE_URL", "http://private-target.invalid:11434")
    answers.append(httpx.Response(503, text="private utterance"))
    with pytest.raises(LLMUnreachableError):
        LLMService().generate_response("private utterance", use_cache=False)
    assert "private-target.invalid" not in caplog.text
    assert "private utterance" not in caplog.text


@pytest.mark.parametrize("name,value", [
    ("LLM_CONNECT_TIMEOUT", "0"), ("LLM_CONNECT_TIMEOUT", "nan"),
    ("LLM_BREAKER_FAILURES", "-1"), ("LLM_BREAKER_FAILURES", "1.2"),
    ("LLM_BREAKER_COOLDOWN_S", "inf"), ("LLM_KEEP_ALIVE", ""),
])
def test_invalid_options_fail_at_start_and_preflight(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        LLMService()
    checks = {item.name: item.status for item in check_llm({"LLM_PROVIDER": "ollama", name: value})}
    assert checks[name] == FAIL


def test_valid_optional_settings_pass_preflight():
    checks = {item.name: item.status for item in check_llm({
        "LLM_PROVIDER": "ollama", "LLM_CONNECT_TIMEOUT": "0.3",
        "LLM_BREAKER_FAILURES": "2", "LLM_BREAKER_COOLDOWN_S": "30",
        "LLM_KEEP_ALIVE": "30m",
    })}
    assert all(checks[name] == PASS for name in (
        "LLM_CONNECT_TIMEOUT", "LLM_BREAKER_FAILURES", "LLM_BREAKER_COOLDOWN_S", "LLM_KEEP_ALIVE"))
