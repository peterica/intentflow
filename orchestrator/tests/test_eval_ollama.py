"""
Measurement mode for a real Ollama model (docs/PHASE5_OLLAMA_EVAL.md).

No test uses the network: httpx is replaced by FakeClient, and the socket guard is
tested on top of fake socket functions.
"""

import contextlib
import json
import socket
from pathlib import Path

import httpx
import pytest
import yaml

from orchestrator.eval import ollama_engine, run_eval
from orchestrator.svc_llm import LLMService

ROOT = Path(__file__).resolve().parents[2]
ROWS = {row["id"]: row for row in run_eval.load_golden()}
MODEL = "qwen2.5:3b-instruct"
OUTPUTS = {
    "에어컨 꺼줘": {"reply_text": "", "actions": [{"name": "aircon_set", "slots": {"power": "off"}}]},
    # Differs from stub_llm_output, which would pass.
    "에어컨 22도로 맞춰줘": {"reply_text": "", "actions": [{"name": "aircon_set", "slots": {"power": "off"}}]},
    "음악 틀어": {"reply_text": "", "actions": [{"name": "nav_destination", "slots": {"dest": "음악"}}]},
}
# No golden row has both a null stub output and a request that reaches the LLM.
NULL_ROW = {**ROWS["g015"], "stub_llm_output": None}
SAMPLE = [NULL_ROW, *(ROWS[i] for i in ("g001", "g002", "g014", "g016", "g017", "g053", "g076"))]


class FakeClient:
    """Stands in for httpx.Client. "공기압" times out in the edge pass only."""
    tags = [{"name": MODEL, "digest": "d1", "size": 4_700_000_000,
             "details": {"parameter_size": "7.6B", "quantization_level": "Q4_K_M"}}]
    requests: list = []

    def __init__(self, base_url="", timeout=None):
        self.timeout = timeout

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return None

    @staticmethod
    def _response(data):
        return httpx.Response(200, json=data, request=httpx.Request("GET", "http://test"))

    def get(self, path):
        return self._response({
            "/api/version": {"version": "0.0-test"},
            "/api/tags": {"models": self.tags},
            "/api/ps": {"models": [{"name": MODEL, "size": 10, "size_vram": 10, "context_length": 4096}]},
        }[path])

    def post(self, url, json):
        self.requests.append((url, json))
        utterance = json["messages"][-1]["content"]
        if "공기압" in utterance:
            if self.timeout < 2:
                raise httpx.ReadTimeout("slow")
            return self._response({"message": {"content": "JSON이 아닌 답"}})
        output = OUTPUTS.get(utterance, {"reply_text": "답이에요.", "actions": []})
        return self._response({"message": {"content": _dump(output)}})

    @contextlib.contextmanager
    def stream(self, method, url, json):
        """The same answer as one streamed message."""
        response = self.post(url, json)
        yield self._response({**response.json(), "done": True})


def _dump(data):
    return json.dumps(data, ensure_ascii=False)


@pytest.fixture
def fake_ollama(monkeypatch):
    for key in ("LLM_BASE_URL", "LLM_MODEL", "LLM_TEMPERATURE", "LLM_MAX_TOKENS"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(httpx, "Client", FakeClient)
    monkeypatch.setattr(FakeClient, "requests", [])
    return FakeClient


@pytest.fixture
def report(fake_ollama):
    return ollama_engine.measure(SAMPLE)


def _result(results, row_id):
    return next(r for r in results if r["id"] == row_id)


# --- The stub stays the default ---------------------------------------------------

def test_default_provider_is_the_offline_stub(tmp_path, monkeypatch):
    monkeypatch.setattr(ollama_engine, "measure", lambda *a: pytest.fail("the real model was used"))
    out = tmp_path / "e.json"
    assert run_eval.main(["--out-json", str(out), "--out-md", str(tmp_path / "e.md")]) == 0
    assert out.read_bytes() == (run_eval.REPORTS / "eval_after.json").read_bytes()
    assert json.loads(out.read_text("utf-8"))["network_attempts"] == 0


@pytest.mark.parametrize("option", [
    ["--mode", "both"], ["--gate"], ["--update-baseline"], ["--trace", "g001"],
])
def test_ollama_mode_has_no_gate_or_baseline(option):
    with pytest.raises(SystemExit):
        run_eval.main(["--provider", "ollama", *option])


# --- Network guard ----------------------------------------------------------------

@pytest.fixture
def guarded(monkeypatch):
    """The guard for Ollama at 127.0.0.1, over a fake resolver and a fake connect."""
    addresses = {"ollama.test": "192.168.0.9", "public.test": "93.184.216.34"}
    connected = []
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (addresses.get(host, "104.18.0.1"), port))])
    monkeypatch.setattr(socket.socket, "connect", lambda sock, address: connected.append(address))

    def install(base_url):
        guard = ollama_engine.NetworkGuard(base_url)
        for target, name, value in guard.patches():
            monkeypatch.setattr(target, name, value)
        return guard, connected
    return install


def test_guard_allows_only_the_configured_host(guarded):
    guard, connected = guarded("http://ollama.test:11434")
    socket.create_connection(("ollama.test", 11434)).close()
    assert connected == [("192.168.0.9", 11434)] and guard.connections == 1
    assert guard.blocked == []


@pytest.mark.parametrize("destination", [
    ("api.openai.com", 443), ("api.anthropic.com", 443), ("ollama.test", 443),
])
def test_guard_refuses_and_records_other_destinations(guarded, destination):
    guard, connected = guarded("http://ollama.test:11434")
    with pytest.raises(OSError):
        socket.create_connection(destination)
    with pytest.raises(OSError):  # without a name lookup
        socket.socket().connect(("104.18.0.1", 443))
    assert connected == [] and guard.connections == 0
    assert len(guard.blocked) == 2 and destination[0] in guard.blocked[0]


def test_guard_refuses_a_public_address_even_if_configured(guarded):
    guard, connected = guarded("https://public.test")
    with pytest.raises(OSError):
        socket.create_connection(("public.test", 443))
    assert connected == [] and guard.blocked


# --- Measurement ------------------------------------------------------------------

def test_real_output_is_used_instead_of_the_stub(report):
    replay = report["replay"]["after"]["results"]
    assert _result(replay, "g001")["actual"]["action_slots"] == {"power": "off"}
    assert not _result(replay, "g001")["passed"]
    assert _result(replay, "g002")["passed"]


def test_row_with_null_stub_output_reaches_the_llm(report):
    edge = _result(report["edge"]["results"], "g015")
    assert edge["llm_called"] and edge["actual"]["source"] == "llm"


def test_degraded_row_does_not_reach_the_llm(report):
    edge = _result(report["edge"]["results"], "g076")
    assert not edge["llm_called"] and edge["passed"]


def test_rows_are_split_by_the_llm_span(report):
    called = {r["id"] for r in report["edge"]["results"] if r["llm_called"]}
    assert called == {"g001", "g002", "g014", "g015", "g017"} == set(report["raw"])
    summary = report["edge"]["summary"]
    assert (summary["all"]["count"], summary["llm"]["count"], summary["no_llm"]["count"]) == (8, 5, 3)


def test_timeout_and_unusable_output_are_counted(report):
    edge = _result(report["edge"]["results"], "g014")
    assert edge["llm_error"] == "LLMTimeoutError" and edge["actual"]["degraded"]
    assert report["budget"]["edge_timeout_fallbacks"] == 1
    assert report["raw"]["g014"]["text"] == "JSON이 아닌 답"
    assert _result(report["replay"]["after"]["results"], "g014")["actual"]["degraded"]


def test_correction_is_compared_on_the_same_output(report):
    before, after = (_result(report["replay"][m]["results"], "g017") for m in ("before", "after"))
    assert before["actual"]["action_name"] == "nav_destination"
    assert after["actual"]["action_name"] == "media_play"


def test_action_risk_counts_both_sides(report):
    risk = report["replay"]["after"]["action_risk"]
    assert risk == {"unconfirmed_wrong": ["g001"], "needless_clarify": []}

    def result(grade, name=None, slots=None, follow_up=None):
        return {"actual": {"risk_grade": grade, "action_name": name, "action_slots": slots,
                           "follow_up_type": follow_up}}

    rows = [ROWS[i] for i in ("g001", "g001", "g028", "g083", "g009")]
    assert ollama_engine.action_risk(rows, [
        result("SAFE_ACTION", "aircon_set", {"temp": 22, "power": "on"}),  # right
        result("READ", follow_up="clarify"),
        result("SAFE_ACTION", "radio_tune", {"freq": 93.5}),
        result("READ", follow_up="clarify"),  # expects BLOCKED
        result("CONFIRM_ACTION", "phone_call", {"target": "시청"}, "confirm"),  # confirmed first
    ]) == {"unconfirmed_wrong": ["g028"], "needless_clarify": ["g001"]}


def test_requests_match_the_edge_call(report, fake_ollama):
    # Warm-up, 5 edge calls, 5 raw calls; the replay sends nothing.
    assert len(fake_ollama.requests) == 11
    for url, payload in fake_ollama.requests:
        assert url == "http://localhost:11434/api/chat" and payload["model"] == MODEL
        assert payload["messages"][0]["content"] == ollama_engine.edge_policy.LLM_SYSTEM_PROMPT
        assert "keep_alive" not in payload


def test_report_files(tmp_path, fake_ollama, capsys):
    golden = tmp_path / "golden.jsonl"
    golden.write_text("".join(_dump(row) + "\n" for row in SAMPLE), "utf-8")
    out_json, out_md = tmp_path / "o.json", tmp_path / "o.md"
    assert run_eval.main(["--provider", "ollama", "--golden", str(golden),
                          "--out-json", str(out_json), "--out-md", str(out_md)]) == 0
    data = json.loads(out_json.read_text("utf-8"))
    for name in ("edge_response", "edge_response_llm_rows", "llm_span", "raw_llm"):
        assert set(data["latency_ms"][name]) == {"count", "p50", "p95", "max"}
    assert {s: b["limit_ms"] for s, b in data["budget"]["states"].items()} == {
        "ONLINE": 1200}
    assert data["budget"]["states"]["ONLINE"]["rate"] == 1.0
    assert "g001" in {e["id"] for e in data["replay"]["after"]["errors"]}
    assert data["network"]["blocked_attempts"] == []
    assert data["model"]["digest"] == "d1"
    markdown = out_md.read_text("utf-8")
    assert "p95" in markdown and "통과율" in markdown and "에어컨 22도로 맞춰줘" in markdown


def test_default_report_files_do_not_replace_the_stub_reports(tmp_path, fake_ollama, monkeypatch):
    monkeypatch.setattr(run_eval, "REPORTS", tmp_path)
    monkeypatch.setattr(run_eval, "load_golden", lambda path: SAMPLE)
    assert run_eval.main(["--provider", "ollama"]) == 0
    assert {p.name for p in tmp_path.iterdir()} == {"ollama_after.json", "ollama_after.md"}


def test_a_blocked_attempt_fails_the_run(tmp_path, report, monkeypatch, capsys):
    report["network"]["blocked_attempts"] = ["('api.openai.com', 443)"]
    monkeypatch.setattr(ollama_engine, "measure", lambda *a: report)
    monkeypatch.setattr(run_eval, "REPORTS", tmp_path)
    assert run_eval.main(["--provider", "ollama"]) == 1
    assert "FAIL" in capsys.readouterr().out


@pytest.mark.parametrize("tags, reason", [
    ([], "ollama pull"),
    ([{**FakeClient.tags[0], "remote_host": "https://ollama.com"}], "cloud"),
])
def test_missing_or_remote_model_stops(tmp_path, fake_ollama, monkeypatch, capsys, tags, reason):
    monkeypatch.setattr(fake_ollama, "tags", tags)
    monkeypatch.setattr(run_eval, "REPORTS", tmp_path)
    assert run_eval.main(["--provider", "ollama"]) == 1
    assert "STOP" in (out := capsys.readouterr().out) and reason in out
    assert fake_ollama.requests == [] and not list(tmp_path.iterdir())


def test_unreachable_server_stops(fake_ollama, monkeypatch):
    def refuse(self, path):
        raise httpx.ConnectError("refused")
    monkeypatch.setattr(fake_ollama, "get", refuse)
    with pytest.raises(ollama_engine.OllamaUnavailable, match="no Ollama at"):
        ollama_engine.model_info(LLMService(provider="ollama"))


def test_distribution():
    assert ollama_engine.distribution(list(range(1, 101))) == {
        "count": 100, "p50": 50, "p95": 95, "max": 100}
    assert ollama_engine.distribution([])["p95"] is None


# --- Configuration ----------------------------------------------------------------

def test_ollama_service_needs_its_profile():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text("utf-8"))
    services = compose["services"]
    assert services["ollama"]["profiles"] == ["ollama"]
    assert {name for name, s in services.items() if not s.get("profiles")} == {
        "weaviate", "orchestrator"}
    assert set(services["orchestrator"]["depends_on"]) == {"weaviate"}
    assert "ollama-data" in compose["volumes"]


def test_env_sample_uses_the_existing_keys():
    lines = (ROOT / ".env.sample").read_text("utf-8").splitlines()
    keys = {line.partition("=")[0] for line in lines if line and not line.startswith("#")}
    assert {"LLM_PROVIDER", "LLM_MODEL", "LLM_BASE_URL", "LLM_TIMEOUT"} <= keys
    assert not any(key.startswith("OLLAMA_") for key in keys)
