"""scripts/preflight_v1.py. No Docker, Weaviate or model is used, and every secret is made up."""

import os

import pytest

from scripts import preflight_v1 as preflight
from scripts.preflight_v1 import FAIL, PASS, SKIP, WARN, Unknown

SECRETS = {
    "EDGE_API_KEYS": "dummy-edge-key-1, dummy-edge-key-2",
    "VOICE_API_KEYS": "dummy-voice-key",
    "LLM_API_KEY": "dummy-llm-key",
    "ALERT_WEBHOOK_URL": "https://hooks.slack.example/services/dummy",
    "ALERT_TELEGRAM_BOT_TOKEN": "000000:dummy-token",
    "ALERT_TELEGRAM_CHAT_ID": "-1000000000001",
}
GOOD = {**SECRETS, "LLM_BASE_URL": "http://host.docker.internal:11434", "EMB_DIM": "768"}


def docker(states):
    """A fake `docker`: container name -> "status health"; a name left out does not exist."""
    return lambda *args: "27.0" if args[0] == "version" else states.get(args[-1])


HEALTHY = {"intentflow-weaviate": "running healthy", "intentflow-orchestrator": "running healthy"}


@pytest.fixture
def run(monkeypatch, tmp_path, capfd):
    """Run main() with a .env of these settings; returns the exit code, results and output."""
    for name in {*preflight.CHECKED_VARIABLES, *SECRETS}:
        monkeypatch.delenv(name, raising=False)

    def _run(env=GOOD, *args, dims=(768, 768), states=HEALTHY, raw=""):
        def read(value):
            if isinstance(value, str):
                raise Unknown(value)
            return value

        path = tmp_path / ".env"
        path.write_text("".join(f"{k}={v}\n" for k, v in env.items()) + raw, "utf-8")
        monkeypatch.setattr(preflight, "model_dimension", lambda env, download: read(dims[0]))
        monkeypatch.setattr(preflight, "collection_dimension", lambda env: read(dims[1]))
        fake = docker(states) if states is not None else lambda *args: None
        checks = preflight.check_containers
        monkeypatch.setattr(preflight, "check_containers", lambda: checks(fake))
        try:
            code = preflight.main(["--env-file", str(path), *args])
        finally:
            monkeypatch.setattr(preflight, "check_containers", checks)
        output = "".join(capfd.readouterr())
        results = {}
        for line in output.splitlines()[:-1]:
            if "  " in line and ": " in line:
                status, rest = line.split("  ", 1)
                results[rest.split(": ")[0]] = status
        return code, results, output

    return _run


def test_a_ready_machine_passes(run):
    code, results, output = run()
    assert code == 0
    assert {s for s in results.values()} == {PASS, SKIP}  # SKIP: the optional containers
    assert "EDGE_API_KEYS: 2 key(s) set" in output
    assert run(GOOD, "--strict")[0] == 0


def test_no_secret_is_printed(run):
    leaky = {**GOOD, "LLM_BASE_URL": "http://user:dummy-password@llm.example:1/dummy-path",
             "LLM_MODEL": "dummy-voice-key",  # pasted into the wrong line
             "VDB_PORT": "dummy-port", "EDGE_LLM_MAX_IN_FLIGHT": "dummy-limit"}
    for states in (HEALTHY, None):
        _, _, output = run(leaky, states=states, raw="dummy broken line\n")
        assert "http://llm.example:1" in output
        assert "dummy" not in output
        for value in SECRETS.values():
            assert value not in output


def test_docker_errors_are_not_printed(monkeypatch, tmp_path, capfd):
    """Compose quotes the line of .env it cannot read."""
    binary = tmp_path / "docker"
    binary.write_text("#!/bin/sh\necho 'dummy-secret' >&2\nexit 1\n")
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    assert [r.status for r in preflight.check_containers()] == [SKIP]
    assert "dummy-secret" not in "".join(capfd.readouterr())


@pytest.mark.parametrize("value, status", [
    (None, PASS), ("", PASS), ("2", PASS), ("0", PASS), ("-1", FAIL), ("two", FAIL), ("1.5", FAIL),
])
def test_max_in_flight(run, value, status):
    code, results, _ = run({**GOOD, **({} if value is None else {"EDGE_LLM_MAX_IN_FLIGHT": value})})
    assert results["EDGE_LLM_MAX_IN_FLIGHT"] == status
    assert code == (status == FAIL)


@pytest.mark.parametrize("value, status", [
    (None, PASS), ("", PASS), ("60", PASS), ("0", PASS), ("-1", FAIL), ("inf", FAIL), ("1m", FAIL),
])
def test_session_ttl(run, value, status):
    code, results, _ = run({**GOOD, **({} if value is None else {"EDGE_SESSION_TTL_S": value})})
    assert results["EDGE_SESSION_TTL_S"] == status
    assert code == (status == FAIL)


@pytest.mark.parametrize("name", ["EDGE_API_KEYS", "VOICE_API_KEYS"])
@pytest.mark.parametrize("value", ["", " , "])
def test_empty_keys_warn(run, name, value):
    env = {**GOOD, name: f'"{value}"'}
    code, results, _ = run(env)
    assert (code, results[name]) == (0, WARN)
    assert run(env, "--strict")[0] == 1


@pytest.mark.parametrize("name, value, status", [
    ("LLM_PROVIDER", "olama", FAIL), ("LLM_PROVIDER", "openai", WARN),
    ("LLM_MODEL", "", FAIL), ("LLM_BASE_URL", "", FAIL), ("LLM_BASE_URL", "ollama:11434", FAIL),
    ("LLM_BASE_URL", "http://localhost:11434", WARN), ("LLM_BASE_URL", "http://ollama:x", FAIL),
    ("VDB_HOST", "weaviate", FAIL), ("VDB_PORT", "0", FAIL), ("VDB_PORT", "http", FAIL),
    ("VDB_COLLECTION", "", FAIL), ("EMB_MODEL_NAME", "", FAIL),
])
def test_other_settings(run, name, value, status):
    code, results, _ = run({**GOOD, name: value})
    assert results[name] == status
    assert code == (status == FAIL)


@pytest.mark.parametrize("dims, model, stored, code", [
    ((768, 768), PASS, PASS, 0),
    ((384, 768), FAIL, PASS, 1),
    ((768, 384), PASS, FAIL, 1),  # the model was changed without storing the intents again
    ((768, "Weaviate not reachable"), PASS, SKIP, 0),
    (("not downloaded", "no intent is stored"), SKIP, SKIP, 0),
])
def test_dimension(run, dims, model, stored, code):
    exit_code, results, _ = run(dims=dims)
    assert (results["model dimension"], results["stored dimension"]) == (model, stored)
    assert exit_code == code


@pytest.mark.parametrize("value, status", [("384", WARN), (None, WARN), ("x", FAIL)])
def test_shown_dimension(run, value, status):
    env = {k: v for k, v in GOOD.items() if k != "EMB_DIM"}
    code, results, _ = run(env if value is None else {**env, "EMB_DIM": value})
    assert (results["EMB_DIM"], code) == (status, int(status == FAIL))


def test_without_docker_the_containers_are_skipped(run):
    code, results, _ = run(states=None)
    assert (code, results["docker"]) == (0, SKIP)
    assert not set(preflight.CONTAINERS) & set(results)


@pytest.mark.parametrize("name, state, status", [
    ("intentflow-weaviate", None, FAIL), ("intentflow-weaviate", "running unhealthy", FAIL),
    ("intentflow-orchestrator", "running starting", FAIL),
    ("intentflow-orchestrator", "exited none", FAIL),
    ("intentflow-ollama", None, SKIP), ("intentflow-ollama", "running unhealthy", WARN),
    ("intentflow-alertmanager", "running none", PASS),
    ("intentflow-alertmanager", "restarting none", WARN),
])
def test_container_states(run, name, state, status):
    code, results, _ = run(states={k: v for k, v in {**HEALTHY, name: state}.items() if v})
    assert (results[name], code) == (status, int(status == FAIL))


def test_container_names_are_those_of_the_compose_files():
    import yaml
    names = set()
    for file in ("docker-compose.yml", "docker-compose.monitoring.yml"):
        services = yaml.safe_load((preflight.ROOT / file).read_text("utf-8"))["services"]
        names |= {service["container_name"] for service in services.values()}
    assert set(preflight.CONTAINERS) == names


def test_monitoring_ports_bind_to_loopback_by_default():
    import yaml

    services = yaml.safe_load(
        (preflight.ROOT / "docker-compose.monitoring.yml").read_text("utf-8")
    )["services"]
    assert services["prometheus"]["ports"] == ["127.0.0.1:${PROMETHEUS_PORT:-9090}:9090"]
    assert services["grafana"]["ports"] == ["127.0.0.1:${GRAFANA_PORT:-3000}:3000"]
    assert services["alertmanager"]["ports"] == ["127.0.0.1:9093:9093"]


def test_shell_value_that_hides_the_env_file_warns(run, monkeypatch):
    monkeypatch.setenv("EDGE_LLM_MAX_IN_FLIGHT", "2")
    code, results, output = run({**GOOD, "EDGE_LLM_MAX_IN_FLIGHT": "-1"})
    assert (code, results[".env"]) == (0, WARN)
    assert "EDGE_LLM_MAX_IN_FLIGHT" in output.splitlines()[0]
