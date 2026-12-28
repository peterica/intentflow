"""
Startup smoke tests.

The app must import through the package path (`orchestrator.app`) and answer
/health without models, Weaviate, an LLM or the heavy optional packages.
Each app check runs in a fresh interpreter so that modules, environment and
log files of other tests cannot influence it.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

# None in sys.modules makes `import <name>` fail, even where the package is installed.
SCRIPT = """
import json, sys
for name in ("faster_whisper", "sentence_transformers", "weaviate", "gtts",
             "pydub", "soundfile", "openai", "anthropic"):
    sys.modules[name] = None

from fastapi.testclient import TestClient
from orchestrator.app import app
from orchestrator.router_voice import fallback_handler

with TestClient(app) as client:
    health = client.get("/health")
    config = client.get("/config")

print("RESULT" + json.dumps({
    "health_status": health.status_code,
    "health": health.json(),
    "config_llm": config.json()["llm"],
    "service_llm": {
        "backend": fallback_handler.llm_service.provider,
        "model": fallback_handler.llm_service.model,
    },
}))
"""


def run_app(cwd, **env):
    """Start the app in a fresh interpreter and return the reported result."""
    clean_env = {k: v for k, v in os.environ.items()
                 if not k.startswith(("LLM_", "FALLBACK_", "INTENT_"))}
    clean_env.update(env, PYTHONPATH=str(REPO_ROOT))
    proc = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        cwd=cwd, env=clean_env, capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    line = next(l for l in proc.stdout.splitlines() if l.startswith("RESULT"))
    return json.loads(line[len("RESULT"):])


def test_app_starts_and_health_returns_200(tmp_path):
    result = run_app(tmp_path)
    assert result["health_status"] == 200
    assert result["health"]["ok"] is True


@pytest.mark.parametrize("keys, warned", [("", True), ("dummy-key", False), (",", False)])
def test_startup_warns_when_voice_has_no_key(tmp_path, keys, warned):
    run_app(tmp_path, VOICE_API_KEYS=keys)
    log = (tmp_path / "logs" / "orchestrator.log").read_text()
    assert ("VOICE_API_KEYS is not set" in log) is warned


@pytest.mark.parametrize("provider", ["ollama", "openai", "anthropic", "claude-cli"])
def test_app_config_and_llm_service_agree(tmp_path, provider):
    result = run_app(tmp_path, LLM_PROVIDER=provider, LLM_CLI_PERSONAL_USE="true")
    assert result["config_llm"]["backend"] == provider
    assert result["config_llm"] == result["service_llm"]


def test_lazy_service_is_created_on_first_use_and_retried(monkeypatch):
    from orchestrator import router_voice

    calls = []

    class Service:
        def __init__(self):
            calls.append(1)
            if len(calls) == 1:
                raise ConnectionError("not ready")

        def ping(self):
            return "pong"

    monkeypatch.setattr(router_voice, "SmokeService", Service, raising=False)
    lazy = router_voice._LazyService("orchestrator.router_voice", "SmokeService")
    monkeypatch.setattr(router_voice, "smoke_service", lazy, raising=False)
    with patch("orchestrator.router_voice.smoke_service"):
        pass
    assert calls == []

    with pytest.raises(ConnectionError):
        lazy.ping()
    assert lazy.ping() == "pong"
    assert lazy.ping() == "pong"
    assert len(calls) == 2


def test_installed_weaviate_client_has_the_api_the_code_calls():
    """The other vector tests mock weaviate.Client and cannot notice a wrong major version."""
    weaviate = pytest.importorskip("weaviate")
    from orchestrator.vector_search import VectorSearchEngine

    # Nothing listens on port 1: reaching a connection error proves the call itself is valid.
    with pytest.raises(Exception) as error:
        VectorSearchEngine(host="http://127.0.0.1", port=1, collection="intents")
    assert not isinstance(error.value, (TypeError, AttributeError)), error.value
    assert hasattr(weaviate, "Client")
