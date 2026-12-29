"""Offline tests of orchestrator/eval/load_test.py: its numbers, not the server's speed."""

import json

import httpx
import pytest

from orchestrator.edge_contract import EdgeQueryRequest
from orchestrator.eval import load_test


def row(status=200, code=None, source="llm", degraded=False, latency_ms=700, wall_ms=710.0):
    if status != 200:
        source = degraded = latency_ms = None
    return {"utterance": "u", "status": status, "code": code, "source": source,
            "degraded": degraded, "latency_ms": latency_ms, "wall_ms": wall_ms}


def test_every_payload_follows_the_contract():
    bodies = [load_test.payload(i) for i in range(2 * len(load_test.UTTERANCES))]
    for body in bodies:
        EdgeQueryRequest.model_validate(body)
    assert len({b["request_id"] for b in bodies}) == len(bodies)


def test_summary_counts_errors_as_budget_misses():
    rows = [
        row(latency_ms=100, source="intent"), row(latency_ms=1200),
        row(latency_ms=1201, source="default", degraded=True),
        row(status=503, code="UNAVAILABLE"),
    ]
    summary = load_test.summarize(rows)
    assert summary["within_budget"] == 0.5
    assert summary["degraded"] == 0.25
    assert summary["errors"] == 0.25
    assert summary["errors_by_code"] == {"503 UNAVAILABLE": 1}
    assert (summary["latency_ms_p50"], summary["latency_ms_p95"]) == (1200, 1201)
    assert summary["sources"] == {"default": 1, "intent": 1, "llm": 1}


def test_summary_of_only_errors():
    summary = load_test.summarize([row(status=504, code="DEADLINE_EXCEEDED")])
    assert summary["latency_ms_p95"] is None
    assert (summary["within_budget"], summary["errors"]) == (0.0, 1.0)


def test_unreachable_server_is_an_error_row():
    def refuse(request):
        raise httpx.ConnectError("refused")

    with httpx.Client(transport=httpx.MockTransport(refuse), base_url="http://test") as client:
        result = load_test.send(client, load_test.payload(0))
    assert (result["status"], result["code"]) == (None, "CLIENT_ConnectError")


def test_stage_summary_reads_the_metrics_of_the_app():
    from prometheus_client import generate_latest

    from orchestrator.monitoring import edge_metrics

    before = load_test.edge_samples(generate_latest().decode())
    for seconds in (0.5, 1.0, 1.3):
        edge_metrics.observe_stage("llm", seconds)
    after = load_test.edge_samples(generate_latest().decode())
    assert load_test.stage_summary(before, after) == {
        "llm": {"count": 3, "mean_ms": 933.3, "budget_ms": 1200, "within_budget": 0.6667}
    }


def test_ollama_parallel_is_that_of_the_last_start():
    log = """msg="server config" env="map[OLLAMA_NUM_PARALLEL:1 OLLAMA_ORIGINS:[]]"
srv    load_model: initializing, n_slots = 1, n_ctx_slot = 4096, kv_unified = 'false'
msg="server config" env="map[OLLAMA_NUM_PARALLEL:4 OLLAMA_ORIGINS:[]]"
srv    load_model: initializing, n_slots = 4, n_ctx_slot = 4096, kv_unified = 'false'
"""
    assert load_test.ollama_parallel(log) == {"num_parallel": 4, "slots": 4}
    assert load_test.ollama_parallel("") == {"num_parallel": None, "slots": None}


@pytest.mark.parametrize("backend", ["openai", "anthropic"])
def test_paid_provider_is_refused(monkeypatch, backend):
    sent = []

    def answer(request):
        sent.append(request.url.path)
        return httpx.Response(200, json={"llm": {"backend": backend, "model": "m"}})

    client = httpx.Client(transport=httpx.MockTransport(answer), base_url="http://test")
    monkeypatch.setenv("EDGE_API_KEYS", "key")
    monkeypatch.setattr(load_test.httpx, "Client", lambda **kwargs: client)
    assert load_test.main([]) == 2
    assert sent == ["/config"]


def test_burst_counts_answers_per_burst():
    rows = [{**row(latency_ms=ms, source=source), "burst": burst} for burst, ms, source in (
        (0, 500, "llm"), (0, 1000, "llm"), (1, 500, "llm"), (1, 1250, "default"),
        (2, 1210, "llm"), (2, 90, "default"),
    )]
    assert load_test.burst_summary(rows, 2) == {
        "bursts": 3, "llm_answers": 4, "llm_answers_in_budget": 3,
        "bursts_all_answered": 1, "fallback_latency_ms_p50": 90,
    }


def test_burst_requests_all_need_the_llm():
    sent = []

    def answer(request):
        sent.append(json.loads(request.content)["utterance"])
        return httpx.Response(200, json={"source": "llm", "degraded": False, "latency_ms": 5})

    with httpx.Client(transport=httpx.MockTransport(answer), base_url="http://test") as client:
        rows = load_test.run_burst(client, 2, 3)
    assert [r["burst"] for r in rows] == [0, 0, 1, 1]
    assert len(sent) == 4 and not set(sent) & set(load_test.STORED)
