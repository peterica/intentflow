"""
The failure rehearsals of docs/PHASE17_DEPLOY_VERIFICATION.md with stand-ins: the real LLM client
against a closed port or scripts/slow_ollama.py, and the Telegram template against made-up alerts.
Only localhost is contacted.
"""

import json
import re
import socket
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
import yaml
from fastapi.testclient import TestClient

from orchestrator import app as app_module
from orchestrator import edge_policy, router_edge
from orchestrator.svc_llm import LLMService
from scripts.slow_ollama import serve

ROOT = Path(__file__).resolve().parents[2]
KEY = "dummy-device-key"


def body(**changes):
    return {
        "schema_version": "1.0", "request_id": str(uuid.uuid4()), "session_id": "s_rehearsal",
        "utterance": "타이어 공기압 경고등이 뭐야", "escalation_reason": "unknown",
        "edge_intent": "unknown", "edge_confidence": 0.3, "network_state": "ONLINE",
        "deadline_ms": 2000, **changes,
    }


@pytest.fixture
def api(monkeypatch):
    """The API with a stubbed search and the real Ollama client; api.use(url) points it."""
    monkeypatch.setenv("EDGE_API_KEYS", KEY)
    monkeypatch.delenv("EDGE_LLM_MAX_IN_FLIGHT", raising=False)
    embed, vdb = Mock(), Mock()
    embed.encode.return_value = np.zeros(4)
    vdb.engine.search.return_value = []
    monkeypatch.setattr(router_edge, "embed", embed)
    monkeypatch.setattr(router_edge, "vdb", vdb)
    executor = ThreadPoolExecutor(max_workers=8)
    monkeypatch.setattr(router_edge, "_executor", executor)

    def use(url):
        monkeypatch.setenv("LLM_BASE_URL", url)
        llm = LLMService(provider="ollama")
        monkeypatch.setattr(router_edge, "fallback_handler", SimpleNamespace(llm_service=llm))

    def post(token=KEY, **request):
        headers = {"Content-Type": "application/json"}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        return client.post("/v1/edge/query", headers=headers, **(request or {"json": body()}))

    with TestClient(app_module.app) as client:
        yield SimpleNamespace(use=use, post=post, search=vdb.engine.search)
    executor.shutdown(wait=True)


@pytest.fixture
def ollama():
    """Start scripts/slow_ollama.py in this process."""
    servers = []

    def start(delay):
        server = serve(delay)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return server, f"http://127.0.0.1:{server.server_port}"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def closed_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def assert_fallback(response):
    assert response.status_code == 200
    data = response.json()
    assert (data["degraded"], data["source"]) == (True, "default")
    assert data["reply_text"] == edge_policy.FALLBACK_REPLY


def test_ollama_down_and_back(api, ollama, caplog):
    api.use(f"http://127.0.0.1:{closed_port()}")
    assert_fallback(api.post())
    (record,) = [r for r in caplog.records if r.getMessage() == "Edge LLM call failed"]
    assert record.error_type == "LLMUnreachableError"

    # A stored intent is still answered.
    api.search.return_value = [SimpleNamespace(
        intent_id="intent_hello", score=1.0, metadata={"reply_template": "안녕하세요!"})]
    data = api.post().json()
    assert (data["source"], data["degraded"]) == ("intent", False)

    api.search.return_value = []
    api.use(ollama(0)[1])
    data = api.post().json()
    assert (data["source"], data["degraded"]) == ("llm", False)


def test_slow_llm_is_cut_off_at_its_limit(api, ollama, caplog):
    server, url = ollama(1.5)
    api.use(url)
    started = time.monotonic()
    assert_fallback(api.post())
    assert 1.1 <= time.monotonic() - started < 2.0
    assert server.calls == 1
    assert "LLMTimeoutError" in caplog.text or any(
        getattr(r, "error_type", "") == "TimeoutError" for r in caplog.records)


def test_calls_over_the_limit_do_not_reach_the_llm(api, ollama):
    """EDGE_LLM_MAX_IN_FLIGHT is not set, so the default of 2 applies."""
    server, url = ollama(1.5)
    api.use(url)

    def timed(_):
        started = time.monotonic()
        response = api.post()
        return time.monotonic() - started, response

    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(timed, range(4)))
    for _, response in answers:
        assert_fallback(response)
    assert server.calls == 2
    assert sum(seconds < 1.0 for seconds, _ in answers) == 2


@pytest.mark.parametrize("token", [None, "", "wrong-key"])
def test_bad_key(api, token):
    response = api.post(token=token)
    assert (response.status_code, response.headers["WWW-Authenticate"]) == (401, "Bearer")
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_broken_body(api):
    response = api.post(content=b"{")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_REQUEST"


# --- Telegram ----------------------------------------------------------------

# The same alerts as in the document, where the real amtool renders them.
ALERTS = json.loads(re.search(
    r"<!-- telegram:payload -->\n```json\n(.*?)\n```",
    (ROOT / "docs" / "PHASE17_DEPLOY_VERIFICATION.md").read_text("utf-8"), re.S)[1])


def render(template, data):
    """The part of Go's text/template this message uses; anything else is an error."""
    def fields(text, scope):
        def value(match):
            for name in match[1].split("."):
                scope_value = values[-1][name]
                values.append(scope_value)
            result = values[-1]
            del values[1:]
            assert isinstance(result, str)
            return result
        values = [scope]
        text = re.sub(r"\{\{ \.([\w.]+) \}\}", value, text)
        assert "{{" not in text, f"not supported by this test: {text}"
        return text

    before, inner, after = re.fullmatch(
        r"(.*?)\{\{ range \.Alerts \}\}(.*)\{\{ end \}\}(.*)", template, re.S).groups()
    return fields(before, data) + "".join(
        fields(inner, alert) for alert in data["Alerts"]) + fields(after, data)


def test_telegram_message_for_dummy_alerts(tmp_path):
    """start.sh with dummy values, then the message of the config it chose. Nothing is sent."""
    configs = ROOT / "monitoring" / "alertmanager"
    proc = subprocess.run(
        ["/bin/sh", str(configs / "start.sh")], capture_output=True, text=True, timeout=10,
        env={"PATH": "/usr/bin:/bin", "ALERT_TELEGRAM_BOT_TOKEN": "000000:dummy",
             "ALERT_TELEGRAM_CHAT_ID": "-1000000000001", "ALERTMANAGER_CONFIG_DIR": str(configs),
             "ALERTMANAGER_SECRET_DIR": str(tmp_path), "ALERTMANAGER_BIN": "/usr/bin/true"},
    )
    assert proc.returncode == 0 and "receiver=telegram" in proc.stderr
    assert (tmp_path / "telegram_bot_token").stat().st_mode & 0o777 == 0o600
    rendered = yaml.safe_load((tmp_path / "alertmanager.yml").read_text("utf-8"))
    (telegram,) = rendered["receivers"][0]["telegram_configs"]
    assert telegram["chat_id"] == -1000000000001
    assert (telegram["parse_mode"], telegram["send_resolved"]) == ("", True)

    data = {"Alerts": [
        {"Status": a["status"], "Labels": a["labels"], "Annotations": a["annotations"]}
        for a in ALERTS["alerts"]
    ]}
    assert render(telegram["message"], data) == (
        "[firing] critical: IntentflowApiDown\n"
        "<dummy_1> not reached for 2 minutes.\n"
        "[resolved] warning: EdgeQuerySlow\n"
        "P95 latency is 1.8s.\n"
    )


def test_every_alert_rule_has_what_the_message_shows():
    rules = yaml.safe_load(
        (ROOT / "monitoring/prometheus/alerts/intentflow_alerts.yml").read_text("utf-8"))
    for rule in (r for group in rules["groups"] for r in group["rules"]):
        assert rule["labels"]["severity"] and rule["annotations"]["description"], rule["alert"]
