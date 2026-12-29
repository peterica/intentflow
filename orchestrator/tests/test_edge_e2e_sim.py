"""
scripts/edge_e2e_sim.py: the scenarios pass against the real app with stand-ins for the models,
also over a localhost socket, and they fail if either side breaks the contract. No model, Weaviate
or paid API is used, and every key is made up.
"""

import json
import re
import threading
import time
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import uvicorn
from jsonschema import Draft202012Validator

from orchestrator import app as app_module
from orchestrator import router_edge, router_tools
from orchestrator.edge_contract import EdgeQueryRequest
from orchestrator.vehicle_tools import TOOLS
from scripts import edge_e2e_sim as sim

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = {
    name: Draft202012Validator(json.loads(body)) for name, body in re.findall(
        r"<!-- contract:schema (\w+) -->\n```json\n(.*?)\n```",
        (ROOT / "docs" / "EDGE_CLOUD_CONTRACT.md").read_text("utf-8"), re.S,
    )
}


@pytest.fixture
def cloud():
    mock = sim.MockCloud()
    with mock.running() as client:
        yield mock, client


@pytest.fixture
def run(cloud):
    mock, client = cloud
    return sim.Run(client, mock.key, mock)


def failed(run):
    return [name for status, name, _ in run.results if status == sim.FAIL]


@pytest.fixture
def server(cloud, monkeypatch):
    """The same app on a localhost port; yields (base URL, key)."""
    mock, _ = cloud
    monkeypatch.setattr(app_module.config.llm, "backend", "ollama")
    uv = uvicorn.Server(uvicorn.Config(app_module.app, host="127.0.0.1", port=0, log_config=None))
    thread = threading.Thread(target=uv.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not uv.started and time.monotonic() < deadline:
        time.sleep(0.01)
    assert uv.started
    yield f"http://127.0.0.1:{uv.servers[0].sockets[0].getsockname()[1]}", mock.key
    uv.should_exit = True
    thread.join(10)


# --- Everything passes -------------------------------------------------------------

def test_every_scenario_passes_and_every_body_fits_the_document(run, monkeypatch):
    bodies, send = [], run.send

    def recorded(method, path, headers, body):
        response = send(method, path, headers, body)
        if path == sim.QUERY:
            bodies.append((body, response))
        return response

    monkeypatch.setattr(run, "send", recorded)
    assert sim.run_all(run) == 0
    assert {status for status, _, _ in run.results} == {sim.PASS}

    statuses = set()
    for body, response in bodies:
        statuses.add(response.status_code)
        if body:  # {} is sent on purpose
            assert SCHEMAS["request"].is_valid(body)
        name = "response" if response.status_code == 200 else "error"
        assert [e.message for e in SCHEMAS[name].iter_errors(response.json())] == []
    assert statuses == {200, 401, 503, 504}


def test_server_mode_over_a_socket(server, monkeypatch, capsys):
    url, key = server
    monkeypatch.setenv(sim.KEY_ENV, key)
    assert sim.main(["--base-url", url]) == 0
    output = "".join(capsys.readouterr())
    assert " 0 WARN, 0 FAIL, 2 SKIP" in output  # what only the mock can break
    assert key not in output


# --- A breach is noticed -----------------------------------------------------------

def test_execution_without_a_yes_is_noticed(run):
    with patch.object(sim, "is_confirmed", lambda answer, elapsed_s: True):
        sim.confirmation(run)
    assert {name.split(": ")[0] for name in failed(run)} == {
        "navigation, '아니'", "navigation, unclear answer", "navigation, silence"}


def test_open_authentication_is_noticed(run):
    with patch.object(router_edge, "bearer_matches", lambda request, keys: True):
        sim.authentication(run)
    assert len(failed(run)) == 4


def test_llm_call_in_degraded_is_noticed(run):
    with patch.object(router_edge, "LLM_LIMIT_S", {"ONLINE": 1.2, "DEGRADED": 0.4}):
        sim.timeouts(run)
    assert failed(run) == ["DEGRADED answer comes without the LLM"]


def test_second_execution_of_a_key_is_noticed(run):
    def no_store(session_id, key, action_fingerprint, apply):
        return apply(), False

    with patch.object(router_tools.idempotency, "run", no_store):
        sim.idempotency(run)
    assert {"same Idempotency-Key is replayed", "a replay does not change the state again",
            "same key for another action is a conflict"} <= set(failed(run))


def test_unexpected_answer_is_noticed(run):
    wrong = {**sim.LLM_ANSWERS, "강남역으로 안내해줘": sim.llm_answer("모르겠어요.")}
    with patch.object(sim, "LLM_ANSWERS", wrong):
        sim.commands(run)
        sim.confirmation(run)
    assert "low_confidence '강남역으로 안내해줘'" in failed(run)
    assert len([name for name in failed(run) if name.startswith("navigation, ")]) == 7


def test_one_failure_does_not_fail_the_other_utterances(run):
    with run.mock.fault("down"):
        sim.commands(run)
    # Rules need neither the search nor the LLM.
    assert len(failed(run)) == 11
    assert all(detail == "UNAVAILABLE" for status, _, detail in run.results if status == sim.FAIL)


def test_missing_trace_id_and_foreign_error_body_are_noticed(run):
    edge = run.edge(lambda *args: httpx.Response(502, text="<html>bad gateway</html>"))
    assert edge.delegate("음악 틀어줘", "low_confidence", "media_play").code == "INVALID_RESPONSE"
    assert edge.state == sim.DEGRADED  # still a 5xx
    assert len(edge.problems) == 2


def test_a_stopped_scenario_fails_without_quoting_the_error(run, monkeypatch, capsys):
    def broken(run):
        raise RuntimeError(run.key)

    monkeypatch.setattr(sim, "SCENARIOS", (broken,))
    assert sim.run_all(run) == 1
    output = capsys.readouterr().out
    assert "stopped by RuntimeError" in output and run.key not in output


# --- The edge ----------------------------------------------------------------------

def test_health_check_interval_doubles_up_to_a_minute():
    def down(*args):
        raise ConnectionError

    edge = sim.Edge(down, None)
    for _ in range(2):
        edge.delegate("음악 틀어줘", "low_confidence", "media_play")
    assert edge.state == sim.OFFLINE
    for wait_s in (10, 20, 40, 60, 60):
        probes = edge.probes
        edge.clock.advance(wait_s - 1)
        edge.probe()
        assert edge.probes == probes
        edge.clock.advance(1)
        assert not edge.probe()
        assert edge.probes == probes + 1


def test_new_utterance_cancels_a_pending_confirmation(run):
    edge = run.edge()
    assert edge.delegate("강남역으로 안내해줘", "low_confidence", "nav_destination").reply
    assert edge.delegate("안녕하세요", "unknown").code == "OK"
    assert not edge.answer("응")
    assert edge.executed == []


def test_all_contract_actions_are_covered():
    names = [case.action["name"] for case in sim.CASES if case.action]
    assert set(names) == {t.name for t in TOOLS.values() if t.kind == "write"}
    # The first six are what the device can classify by itself.
    intents = EdgeQueryRequest.model_fields["edge_intent"].annotation.__args__
    assert {*names[:6], "unknown"} == set(intents)


# --- Refusing to start ---------------------------------------------------------------

def test_no_or_unusable_key(monkeypatch, capsys):
    monkeypatch.delenv(sim.KEY_ENV, raising=False)
    assert sim.main([]) == 2
    for key in ("dummy-a,dummy-b", "dummy\nkey", "더미-key"):
        assert sim.main(["--api-key", key]) == 2
        assert key not in "".join(capsys.readouterr())


@pytest.mark.parametrize("url", ["localhost:8000", "ftp://localhost", "http://u:pw@localhost",
                                 "http://localhost:x"])
def test_unusable_base_url(url, capsys):
    assert sim.main(["--api-key", "dummy-key", "--base-url", url]) == 2
    assert url not in "".join(capsys.readouterr())


@pytest.mark.parametrize("config, reason", [
    ({"llm": {"backend": "openai"}}, "paid API"),
    ({"llm": {"backend": "anthropic"}}, "paid API"),
    ({"detail": "Not Found"}, "could be a paid API"),
    ("text", "could be a paid API"),
])
def test_server_with_a_paid_llm_is_refused(config, reason):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=config))
    with httpx.Client(base_url="http://test", transport=transport) as client:
        assert reason in sim.server_problem(client)


def test_unreachable_server(server, capsys):
    url, key = server
    with patch.object(httpx.Client, "get", side_effect=httpx.ConnectError("refused")):
        assert sim.main(["--api-key", key, "--base-url", url]) == 2
    assert "not reachable (ConnectError)" in capsys.readouterr().err
