"""
Is this machine ready for v1.0.0? Checks the settings, the embedding dimension and the
containers, and never changes any of them (docs/PHASE17_DEPLOY_VERIFICATION.md).

    make preflight
    PYTHONPATH=. .venv/bin/python -m scripts.preflight_v1 --strict

Each check ends as PASS, WARN, FAIL or SKIP (could not be checked). Exit code 1 if anything
failed, or with --strict if anything warned. No key, token, webhook URL, chat ID or line of .env
is printed: messages about a bad value name the variable only.
"""

import argparse
import json
import math
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, Mapping, NamedTuple, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # also works as `python scripts/preflight_v1.py`

from dotenv import dotenv_values  # noqa: E402

from orchestrator.config import DEFAULT_LLM_MODELS, DEFAULT_LLM_PROVIDER  # noqa: E402

PASS, WARN, FAIL, SKIP = "PASS", "WARN", "FAIL", "SKIP"

EXPECTED_DIM = 768
# What the app uses when the variable is not set (config.py, svc_embed.py, router_edge.py, edge_context.py).
DEFAULT_EMB_MODEL = "jhgan/ko-sroberta-multitask"
DEFAULT_EMB_DIM = "384"
DEFAULT_MAX_IN_FLIGHT = "2"
DEFAULT_SESSION_TTL_S = "60"

CHECKED_VARIABLES = (
    "EDGE_LLM_MAX_IN_FLIGHT", "EDGE_SESSION_TTL_S", "EDGE_API_KEYS", "VOICE_API_KEYS", "LLM_PROVIDER", "LLM_MODEL",
    "LLM_BASE_URL", "LLM_CONNECT_TIMEOUT", "LLM_BREAKER_FAILURES", "LLM_BREAKER_COOLDOWN_S",
    "LLM_KEEP_ALIVE", "VDB_HOST", "VDB_PORT", "VDB_COLLECTION", "EMB_MODEL_NAME", "EMB_DIM",
)
SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|WEBHOOK|CHAT_ID")

# container_name in the compose files -> must it run?
CONTAINERS = {
    "intentflow-weaviate": True,
    "intentflow-orchestrator": True,
    "intentflow-ollama": False,  # Ollama may run on the host instead
    "intentflow-prometheus": False,
    "intentflow-grafana": False,
    "intentflow-alertmanager": False,
}


class Result(NamedTuple):
    status: str
    name: str
    detail: str


Env = Mapping[str, str]


# --- Settings ----------------------------------------------------------------

def read_env(path: Path, environ: Env) -> dict[str, str]:
    """The settings as the app sees them: a variable of the process wins over .env."""
    values = dotenv_values(path) if path.is_file() else {}
    return {**{k: v or "" for k, v in values.items()}, **environ}


def check_env_file(path: Path, environ: Env) -> list[Result]:
    if not path.is_file():
        return [Result(WARN, ".env", "not found; docker compose does not start without it")]
    values = dotenv_values(path)
    hidden = [name for name in CHECKED_VARIABLES
              if name in environ and name in values and environ[name] != (values[name] or "")]
    if hidden:
        return [Result(WARN, ".env", f"the shell overrides {', '.join(hidden)}; "
                                     "the container uses .env, not the shell")]
    return [Result(PASS, ".env", "found")]


def _url(value: str) -> Optional[str]:
    """scheme://host:port of a usable http URL. Leaves out user:password, path and query."""
    try:
        parts = urllib.parse.urlsplit(value)
        port = f":{parts.port}" if parts.port else ""
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    return f"{parts.scheme}://{parts.hostname}{port}"


def check_max_in_flight(env: Env) -> Result:
    name = "EDGE_LLM_MAX_IN_FLIGHT"
    try:
        limit = int(env.get(name) or DEFAULT_MAX_IN_FLIGHT)
    except ValueError:
        return Result(FAIL, name, "not an integer")
    if limit < 0:
        return Result(FAIL, name, "negative; use 0 for no limit")
    return Result(PASS, name, f"{limit}" + (" (no limit)" if limit == 0 else ""))


def check_session_ttl(env: Env) -> Result:
    name = "EDGE_SESSION_TTL_S"
    try:
        ttl = float(env.get(name, "").strip() or DEFAULT_SESSION_TTL_S)
    except ValueError:
        return Result(FAIL, name, "not a number")
    if not 0 <= ttl < float("inf"):
        return Result(FAIL, name, "must be 0 or a positive number")
    return Result(PASS, name, f"{ttl:g} s" if ttl else "0 (follow-ups are off)")


def check_keys(env: Env, name: str, if_empty: str) -> Result:
    value = env.get(name, "")
    count = len([key for key in value.split(",") if key.strip()])
    if count:
        return Result(PASS, name, f"{count} key(s) set")
    if value:
        return Result(WARN, name, "set but has no usable key; every request gets 401")
    return Result(WARN, name, f"empty; {if_empty}")


def check_llm(env: Env) -> list[Result]:
    provider = env.get("LLM_PROVIDER", DEFAULT_LLM_PROVIDER).lower()
    if provider not in DEFAULT_LLM_MODELS:
        return [Result(FAIL, "LLM_PROVIDER", f"not one of {', '.join(DEFAULT_LLM_MODELS)}")]
    if provider == "ollama":
        results = [Result(PASS, "LLM_PROVIDER", provider)]
    else:
        results = [Result(WARN, "LLM_PROVIDER", f"{provider}; v1.0.0 was measured with ollama")]

    model = env.get("LLM_MODEL", DEFAULT_LLM_MODELS[provider])
    results.append(Result(PASS, "LLM_MODEL", model) if model.strip()
                   else Result(FAIL, "LLM_MODEL", "set but empty"))

    if provider in ("ollama", "claude-cli"):  # /v1/edge/query uses Ollama with both
        url = _url(env.get("LLM_BASE_URL", "http://localhost:11434"))
        if url is None:
            results.append(Result(FAIL, "LLM_BASE_URL", "not an http(s) URL"))
        elif urllib.parse.urlsplit(url).hostname in ("localhost", "127.0.0.1"):
            results.append(Result(WARN, "LLM_BASE_URL", f"{url}; inside a container this is the "
                                                        "container itself (fine with `make run`)"))
        else:
            results.append(Result(PASS, "LLM_BASE_URL", url))
    for name in ("LLM_CONNECT_TIMEOUT", "LLM_BREAKER_COOLDOWN_S"):
        if name not in env:
            continue
        try:
            value = float(env[name])
        except ValueError:
            value = float("nan")
        results.append(Result(PASS, name, f"{value:g} s") if math.isfinite(value) and value > 0
                       else Result(FAIL, name, "must be a positive finite number"))
    if "LLM_BREAKER_FAILURES" in env:
        name = "LLM_BREAKER_FAILURES"
        try:
            value = int(env[name])
        except ValueError:
            value = -1
        results.append(Result(PASS, name, str(value)) if value >= 0
                       else Result(FAIL, name, "must be a nonnegative integer"))
    if "LLM_KEEP_ALIVE" in env:
        results.append(Result(PASS, "LLM_KEEP_ALIVE", "set") if env["LLM_KEEP_ALIVE"].strip()
                       else Result(FAIL, "LLM_KEEP_ALIVE", "must not be empty"))
    return results


def check_vdb(env: Env) -> list[Result]:
    results = []
    url = _url(env.get("VDB_HOST", "http://weaviate"))
    results.append(Result(PASS, "VDB_HOST", url) if url
                   else Result(FAIL, "VDB_HOST", "not an http(s) URL"))
    try:
        port = int(env.get("VDB_PORT", "8080"))
    except ValueError:
        port = 0
    results.append(Result(PASS, "VDB_PORT", str(port)) if 1 <= port <= 65535
                   else Result(FAIL, "VDB_PORT", "not a port number"))
    collection = env.get("VDB_COLLECTION", "intents")
    results.append(Result(PASS, "VDB_COLLECTION", collection)
                   if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", collection)
                   else Result(FAIL, "VDB_COLLECTION", "not a Weaviate class name"))
    return results


def check_emb_model(env: Env) -> Result:
    model = env.get("EMB_MODEL_NAME", DEFAULT_EMB_MODEL)
    if not model.strip():
        return Result(FAIL, "EMB_MODEL_NAME", "set but empty")
    return Result(PASS, "EMB_MODEL_NAME", model)


def check_settings(env: Env) -> list[Result]:
    return [
        check_max_in_flight(env),
        check_session_ttl(env),
        check_keys(env, "EDGE_API_KEYS",
                   "/v1/edge/query and /v1/tools/execute reject every request with 401"),
        check_keys(env, "VOICE_API_KEYS", "/voice/infer is open to anyone who can reach it"),
        *check_llm(env), *check_vdb(env), check_emb_model(env),
    ]


# --- Dimension ---------------------------------------------------------------

class Unknown(Exception):
    """The dimension could not be read; the message says why."""


def model_dimension(env: Env, download: bool = False) -> int:
    """Load the model the app would load. Without `download` only the local cache is used."""
    for name in ("EMB_MODEL_NAME", "EMB_DEVICE"):
        if name in env:
            os.environ[name] = env[name]
    if not download:  # read when huggingface_hub and transformers are imported
        os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    try:
        from orchestrator.svc_embed import EmbedService
        return EmbedService().embedding_dim
    except Exception as e:
        raise Unknown(f"the model did not load here ({type(e).__name__}); it may not be "
                      "downloaded yet") from None


def collection_dimension(env: Env) -> int:
    """Length of a stored vector."""
    host = _url(env.get("VDB_HOST", "http://weaviate"))
    if host is None:
        raise Unknown("VDB_HOST is not usable")
    # The compose service name resolves only between containers; the port is published here.
    if urllib.parse.urlsplit(host).hostname == "weaviate":
        host = "http://localhost"
    collection = env.get("VDB_COLLECTION", "intents")
    query = urllib.parse.urlencode({
        "class": collection[:1].upper() + collection[1:], "limit": 1, "include": "vector",
    })
    url = f"{host}:{env.get('VDB_PORT', '8080')}/v1/objects?{query}"
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            objects = json.load(response).get("objects") or []
    except urllib.error.HTTPError as e:
        raise Unknown(f"Weaviate answered {e.code}; is the collection there?") from None
    except Exception as e:
        raise Unknown(f"Weaviate not reachable ({type(e).__name__})") from None
    if not objects:
        raise Unknown("no intent is stored; run scripts/reseed_intents.py")
    return len(objects[0].get("vector") or [])


def check_dimensions(env: Env, sources: Mapping[str, Callable[[], int]]) -> list[Result]:
    results, known = [], []
    for name, read in sources.items():
        try:
            dim = read()
        except Unknown as e:
            results.append(Result(SKIP, name, str(e)))
            continue
        known.append(dim)
        results.append(Result(PASS, name, str(dim)) if dim == EXPECTED_DIM
                       else Result(FAIL, name, f"{dim}, expected {EXPECTED_DIM}"))

    # Only shown by /config, so a wrong value misleads people but breaks nothing.
    actual = known[0] if known else EXPECTED_DIM
    try:
        shown = int(env.get("EMB_DIM", DEFAULT_EMB_DIM))
    except ValueError:
        return [*results, Result(FAIL, "EMB_DIM", "not an integer; the app does not start")]
    if shown == actual:
        results.append(Result(PASS, "EMB_DIM", str(shown)))
    else:
        origin = "" if "EMB_DIM" in env else " (the default)"
        results.append(Result(WARN, "EMB_DIM", f"/config shows {shown}{origin}, "
                              f"{'actual' if known else 'expected'} is {actual}"))
    return results


# --- Containers --------------------------------------------------------------

def _docker(*args: str) -> Optional[str]:
    """stdout, or None if the command failed. stderr is dropped: it can quote .env."""
    try:
        proc = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout.strip() if proc.returncode == 0 else None


def check_containers(docker: Callable[..., Optional[str]] = _docker) -> list[Result]:
    # `docker inspect` checks state only, not published addresses. The monitoring Compose
    # defaults to 127.0.0.1; an additional Compose override can change the live binding.
    # `docker compose ps` would require .env and the profiles.
    if docker("version", "--format", "{{.Server.Version}}") is None:
        return [Result(SKIP, "docker", "not available here; no container was checked")]
    results = []
    for name, required in CONTAINERS.items():
        state = docker(
            "inspect", "--type", "container", "--format",
            "{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}",
            name,
        )
        problem = FAIL if required else WARN
        if state is None:
            results.append(Result(FAIL, name, "no such container") if required
                           else Result(SKIP, name, "no such container (optional)"))
        elif state == "running healthy":
            results.append(Result(PASS, name, "healthy"))
        elif state == "running none":  # the monitoring services have no healthcheck
            results.append(Result(problem if required else PASS, name, "running, no healthcheck"))
        elif state == "running starting":
            results.append(Result(problem, name, "healthcheck has not passed yet; run this again"))
        else:
            results.append(Result(problem, name, state.removesuffix(" none")))
    return results


# --- Report ------------------------------------------------------------------

def redact(text: str, env: Env) -> str:
    """Last line of defence: a secret pasted into the wrong variable is not printed either."""
    secrets = {part.strip() for name, value in env.items() if SECRET_NAME.search(name)
               for part in (value, *value.split(","))}
    for secret in sorted((s for s in secrets if len(s) >= 6), key=len, reverse=True):
        text = text.replace(secret, "***")
    return text


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dry-run", action=argparse.BooleanOptionalAction, default=True,
                        help="on by default: change, start and download nothing. "
                             "--no-dry-run may download the embedding model")
    parser.add_argument("--strict", action="store_true", help="warnings also give exit code 1")
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    args = parser.parse_args(argv)

    environ = dict(os.environ)
    env = read_env(args.env_file, environ)
    results = [
        *check_env_file(args.env_file, environ),
        *check_settings(env),
        *check_dimensions(env, {
            "model dimension": lambda: model_dimension(env, download=not args.dry_run),
            "stored dimension": lambda: collection_dimension(env),
        }),
        *check_containers(),
    ]
    for result in results:
        print(redact(f"{result.status}  {result.name}: {result.detail}", env))
    count = {s: sum(r.status == s for r in results) for s in (PASS, WARN, FAIL, SKIP)}
    print("preflight: " + ", ".join(f"{n} {status}" for status, n in count.items()))
    return int(count[FAIL] > 0 or (args.strict and count[WARN] > 0))


if __name__ == "__main__":
    sys.exit(main())
