"""
Offline harness: the real app behind TestClient with stubbed model services.

Real: request validation, guardrails, stored-intent mapping, disambiguation, risk
grading, response validation. Stubbed: embedding (hashed character bigrams),
vector search (in-memory cosine over orchestrator/intents/*.yaml) and the LLM,
which returns the `stub_llm_output` written in the golden row. The scores say
nothing about the quality of a real model.
"""

import hashlib
import json
import socket
import time
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional
from unittest.mock import patch

import numpy as np
import yaml
from fastapi.testclient import TestClient

from orchestrator import app as app_module
from orchestrator import router_edge
from orchestrator.edge_context import DEFAULT_TTL_S, TTL_ENV, ContextStore
from orchestrator.svc_llm import LLMProviderError, LLMTimeoutError

DIM = 384
INTENTS_DIR = Path(__file__).resolve().parents[1] / "intents"
API_KEY = "dummy-eval-key"
SESSION_ID = "s_eval_golden"
# Fixed here (the defaults of config.py), so that a local .env cannot change a score.
VDB_CONFIG = SimpleNamespace(topk=5, threshold=0.85)


def stable_uuid4(text: str) -> str:
    """A UUID v4 that depends only on `text`."""
    digest = hashlib.sha256(text.encode()).hexdigest()
    return f"{digest[:8]}-{digest[8:12]}-4{digest[13:16]}-a{digest[17:20]}-{digest[20:32]}"


def encode(text: str) -> np.ndarray:
    """Hashed character bigrams, L2-normalised. Not Python's hash(), which is seeded."""
    vector = np.zeros(DIM)
    padded = f"^{text.strip()}$"
    for first, second in zip(padded, padded[1:]):
        digest = hashlib.blake2b((first + second).encode(), digest_size=4).digest()
        vector[int.from_bytes(digest, "big") % DIM] += 1.0
    return vector / np.linalg.norm(vector)


class StubVectorEngine:
    """Same interface and result shape as the engine router_edge searches."""

    def __init__(self, intents_dir: Path = INTENTS_DIR):
        self._items = []
        for path in sorted(intents_dir.glob("*.yaml")):
            for item in yaml.safe_load(path.read_text("utf-8")).get("items", []):
                metadata = {"reply_template": item.get("reply_template", ""), "action": None}
                for utterance in item["utterances"]:
                    self._items.append((item["intent_id"], metadata, encode(utterance)))

    def search(
        self, query_vector, top_k: int, threshold: float, query_text: Optional[str] = None
    ) -> list[SimpleNamespace]:
        # query_text needs no handling: every utterance has its own vector here, so a
        # registered one already scores 1.0.
        hits = [
            SimpleNamespace(intent_id=intent_id, score=float(vector @ query_vector), metadata=metadata)
            for intent_id, metadata, vector in self._items
        ]
        hits = [hit for hit in hits if hit.score >= threshold]
        return sorted(hits, key=lambda hit: -hit.score)[:top_k]


class StubLLM:
    provider = "stub"

    def __init__(self):
        self.output: Any = None
        self.calls = 0

    def generate_response(self, *args, **kwargs) -> SimpleNamespace:
        self.calls += 1
        error = self.output.get("error")
        if error == "timeout":
            raise LLMTimeoutError("stub timeout")
        if error == "provider":
            raise LLMProviderError("stub provider error")
        return SimpleNamespace(text=json.dumps(self.output, ensure_ascii=False))


class Harness:
    """
    Context manager that answers golden rows.

    `stub_llm_output` of a row: an object is returned as the LLM's JSON,
    {"error": "timeout"|"provider"} raises that error and null means that the LLM
    is switched off (FALLBACK_ENABLED=false).

    A row is a conversation of its own, unless it has a `session`: rows with the same one
    follow each other in it, `after_s` seconds later (default 0, by a clock moved by hand).
    """

    def __init__(self, disambiguation: bool = True):
        self._disambiguation = disambiguation
        self._stack = ExitStack()
        self._llm = StubLLM()
        self._fallback = SimpleNamespace(llm_service=self._llm)
        self.network_attempts: list[Any] = []
        self._skipped_s = 0.0
        self._contexts = ContextStore(clock=lambda: time.monotonic() + self._skipped_s)

    def _socket_patches(self) -> list[tuple[Any, str, Any]]:
        def refuse(*args, **kwargs):
            self.network_attempts.append(args)
            raise OSError("network access during the offline evaluation")

        return [(socket.socket, "connect", refuse), (socket, "getaddrinfo", refuse)]

    def _prepare(self, row: dict[str, Any]) -> None:
        """Set what the LLM answers to this row."""
        self._llm.output = row["stub_llm_output"]
        self._fallback.llm_service = None if row["stub_llm_output"] is None else self._llm

    def __enter__(self) -> "Harness":
        with ExitStack() as stack:  # undoes the patches if one of them fails
            for target, name, value in (
                *self._socket_patches(),
                (router_edge, "embed", SimpleNamespace(encode=encode)),
                (router_edge, "vdb", SimpleNamespace(engine=StubVectorEngine())),
                (router_edge, "fallback_handler", self._fallback),
                (router_edge, "get_config", lambda: SimpleNamespace(vdb=VDB_CONFIG)),
                (router_edge, "DISAMBIGUATION_ENABLED", self._disambiguation),
                (router_edge, "contexts", self._contexts),
            ):
                stack.enter_context(patch.object(target, name, value))
            stack.enter_context(patch.dict("os.environ", {
                router_edge.API_KEYS_ENV: API_KEY, TTL_ENV: str(DEFAULT_TTL_S)}))
            self._client = stack.enter_context(TestClient(app_module.app))
            self._stack = stack.pop_all()
        return self

    def __exit__(self, *exc_info) -> Optional[bool]:
        return self._stack.__exit__(*exc_info)

    def ask(self, row: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        """Send one golden row; returns (HTTP status, body)."""
        self._prepare(row)
        self._skipped_s += row.get("after_s", 0)
        if "session" not in row:
            self._contexts.forget(SESSION_ID)
        response = self._client.post(
            "/v1/edge/query",
            headers={
                "Authorization": f"Bearer {API_KEY}",
                "X-Trace-Id": stable_uuid4(f"trace {row['id']}"),
            },
            json={
                "schema_version": "1.0",
                "request_id": stable_uuid4(f"request {row['id']}"),
                "session_id": row.get("session", SESSION_ID),
                **{key: row[key] for key in (
                    "utterance", "escalation_reason", "edge_intent", "edge_confidence",
                    "network_state", "deadline_ms", "risk_hint",
                )},
            },
        )
        return response.status_code, response.json()
