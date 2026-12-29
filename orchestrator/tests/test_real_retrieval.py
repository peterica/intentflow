"""
Real embedding model + real Weaviate (issue #47). Nothing between the utterance and the
matched intent is mocked; the LLM is never called.

Skipped unless WEAVIATE_TEST_URL is set. The first run downloads EMB_MODEL_NAME (420 MB):

    WEAVIATE_TEST_URL=http://localhost:8080 PYTHONPATH=.:orchestrator \
        python -m pytest -q -rs orchestrator/tests/test_real_retrieval.py

It creates its own collection and deletes it afterwards; stored intents are not touched.
"""

import os
import urllib.request
import uuid
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from orchestrator import config, router_edge
from orchestrator.eval import intent_coverage
from orchestrator.intent_loader import IntentLoader

WEAVIATE_URL = os.getenv("WEAVIATE_TEST_URL", "").rstrip("/")
INTENT_FILES = sorted((Path(__file__).parents[1] / "intents").glob("*.yaml"))
API_KEY = "real-retrieval-test-key"

pytestmark = pytest.mark.skipif(not WEAVIATE_URL, reason="WEAVIATE_TEST_URL not set")


@pytest.fixture(scope="module")
def stack():
    """The services the edge router uses, on a freshly seeded collection of their own."""
    from orchestrator.svc_embed import EmbedService
    from orchestrator.svc_vector import VectorService

    host, port = WEAVIATE_URL.rsplit(":", 1)
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("VDB_HOST", host)
        patch.setenv("VDB_PORT", port)
        # Lower-case first letter like the default "intents".
        patch.setenv("VDB_COLLECTION", f"intents_test_{uuid.uuid4().hex}")
        patch.setenv("INTENT_THRESH", "0.85")
        patch.setattr(config, "_config", None)

        embed, vector = EmbedService(), VectorService()
        loader = IntentLoader(vector.engine.client, vector.collection)
        healthy_before_seed = vector.health_check()
        try:
            loader.create_schema(embed.embedding_dim)
            intents = [i for path in INTENT_FILES for i in loader.load_from_yaml(path)]
            indexed = loader.index_all(intents, embed)
            yield {
                "embed": embed, "vector": vector, "loader": loader, "intents": intents,
                "indexed": indexed, "healthy_before_seed": healthy_before_seed,
            }
        finally:
            loader.clear_collection()


def test_weaviate_is_ready():
    with urllib.request.urlopen(f"{WEAVIATE_URL}/v1/.well-known/ready", timeout=5) as response:
        assert response.status == 200


def test_health_check_needs_the_collection(stack):
    healthy, message = stack["healthy_before_seed"]
    assert not healthy and "not found" in message
    assert stack["vector"].health_check() == (True, "OK")
    assert stack["vector"].engine.health_check() == (True, "OK")


def test_all_intent_files_are_stored(stack):
    assert len(INTENT_FILES) == 8
    assert len({i["intent_id"] for i in stack["intents"]}) == 28
    assert stack["indexed"] == (28, 0)
    assert stack["loader"].get_stats() == {
        "total_intents": 28, "collection": stack["vector"].collection
    }


def test_stored_vectors_have_the_dimension_of_the_model(stack):
    """The model decides it. EMB_DIM and the argument of create_schema() do not."""
    stored = stack["vector"].engine.client.data_object.get(
        class_name=stack["vector"].collection, with_vector=True, limit=28
    )["objects"]
    assert {len(o["vector"]) for o in stored} == {stack["embed"].embedding_dim}


@pytest.mark.parametrize("utterance, intent_id", [
    # Stored utterances
    ("지금 몇 시야", "intent_time_now"),
    ("오늘 며칠이야", "intent_date_now"),
    ("음악 틀어줘", "intent_play_music"),
    # Not stored
    ("지금 몇 시인지 알려줘", "intent_time_now"),
    ("음악 좀 틀어줄래", "intent_play_music"),
])
def test_utterance_finds_its_intent(stack, utterance, intent_id):
    hits = stack["vector"].search(stack["embed"].encode(utterance))
    assert hits and hits[0]["id"] == intent_id
    assert 0.85 <= hits[0]["score"] <= 1.0
    stored = next(i for i in stack["intents"] if i["intent_id"] == intent_id)
    assert hits[0]["meta"]["reply_template"] == stored["reply_template"]
    assert hits[0]["meta"]["utterances"] == stored["utterances"]


def test_registered_utterances_find_their_intent(stack):
    """All of them, because the registered text is compared too (docs/PHASE16_INTENT_MATCHING.md)."""
    rows = intent_coverage.measure(
        stack["vector"].engine, stack["embed"], stack["intents"], len(stack["intents"])
    )
    result = intent_coverage.summarize(rows)
    assert result["utterances"] == sum(len(i["utterances"]) for i in stack["intents"])
    assert result["wrong"] == []
    assert result["below"] == []


def test_vectors_alone_still_miss_two_registered_utterances(stack):
    """Why the text is compared: the mean vectors of other intents are nearer to these two."""
    rows = intent_coverage.measure(
        stack["vector"].engine, stack["embed"], stack["intents"], len(stack["intents"]),
        vector_only=True,
    )
    wrong = intent_coverage.summarize(rows)["wrong"]
    assert {r["utterance"] for r in wrong} == {"반갑습니다", "요일"}


@pytest.mark.parametrize("utterance, intent_id", [
    ("반갑습니다", "intent_hello"),
    ("반갑습니다.", "intent_hello"),
    ("요일", "intent_date_now"),
    ("요일?", "intent_date_now"),
    ("더워", "intent_temperature_down"),
])
def test_former_mismatches_as_voice_infer_searches(stack, utterance, intent_id):
    hits = stack["vector"].search(stack["embed"].encode(utterance), text=utterance)
    assert hits and hits[0]["id"] == intent_id
    assert len({h["id"] for h in hits}) == len(hits)


@pytest.mark.parametrize("utterance", ["더워요", "너무 더워", "좀 덥네"])
def test_hot_never_raises_the_temperature(stack, utterance):
    hits = stack["vector"].search(stack["embed"].encode(utterance), text=utterance)
    assert not hits or hits[0]["id"] == "intent_temperature_down"


def test_unrelated_utterance_finds_nothing(stack):
    assert stack["vector"].search(stack["embed"].encode("서울의 수도는 어디야")) == []


def test_vector_of_another_dimension_is_an_error(stack):
    """A changed EMB_MODEL_NAME without reindexing must not look like "no match"."""
    wrong = np.ones(stack["embed"].embedding_dim // 2, dtype=np.float32)
    with pytest.raises(RuntimeError):
        stack["vector"].engine.search(wrong)
    with pytest.raises(RuntimeError):
        stack["vector"].engine.search(wrong, query_text="요일")


def test_edge_query_answers_from_the_stored_intent(stack, monkeypatch):
    from orchestrator.app import app

    monkeypatch.setenv("EDGE_API_KEYS", API_KEY)
    monkeypatch.setattr(router_edge, "embed", stack["embed"])
    monkeypatch.setattr(router_edge, "vdb", stack["vector"])
    response = TestClient(app).post(
        "/v1/edge/query",
        headers={"Authorization": f"Bearer {API_KEY}"},
        json={
            "schema_version": "1.0", "request_id": str(uuid.uuid4()),
            "session_id": "real_retrieval", "utterance": "음악 틀어줘",
            "escalation_reason": "low_confidence", "edge_intent": "media_play",
            "edge_confidence": 0.5,
            "network_state": "DEGRADED",  # the LLM is not called
            "deadline_ms": 2000,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["source"], body["intent_id"]) == ("intent", "intent_play_music")
    assert body["action"] == {"name": "media_play", "slots": {"action": "play"}}
    assert body["degraded"] is False
