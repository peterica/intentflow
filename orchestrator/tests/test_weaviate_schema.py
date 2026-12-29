"""
Tests for the Weaviate schema and collection naming (issue #6).

The round-trip test needs a disposable server and is skipped unless
WEAVIATE_TEST_URL is set, e.g. WEAVIATE_TEST_URL=http://localhost:8080
"""

import os
import uuid
from unittest.mock import Mock, patch

import numpy as np
import pytest

from orchestrator.intent_loader import IntentLoader
from orchestrator.vector_search import VectorSearchEngine, decode_action

ACTIONS = {
    "nested": {
        "type": "api_call",
        "endpoint": "/api/조명",
        "payload": {"state": "on", "brightness": 80, "tags": ["a"], "none": None},
    },
    "empty_nested": {"name": "get_time", "params_schema": {}},
    "empty": {},
    "missing": None,
}


class OneHotEmbedder:
    """Gives every intent its own axis, so the expected match is exact."""

    def encode(self, text):
        vector = np.zeros(384, dtype=np.float32)
        vector[list(ACTIONS).index(text)] = 1.0
        return vector


def make_engine(client, collection="intents"):
    with patch("orchestrator.vector_search.weaviate.Client", return_value=client):
        return VectorSearchEngine("http://localhost", 8080, collection)


def test_schema_declares_no_object_property():
    """The server rejects object properties without nestedProperties (422)."""
    client = Mock()
    client.schema.get.side_effect = Exception("not found")
    IntentLoader(client, "intents").create_schema()

    properties = client.schema.create_class.call_args[0][0]["properties"]
    types = {p["name"]: p["dataType"] for p in properties}
    assert types["action"] == ["text"]
    assert ["object"] not in types.values()


@pytest.mark.parametrize("name", ACTIONS)
def test_action_survives_encoding(name):
    client = Mock()
    intent = {"intent_id": name, "utterances": [name], "action": ACTIONS[name]}
    assert IntentLoader(client, "intents").index_intent(intent, OneHotEmbedder())

    stored = client.data_object.create.call_args[1]["data_object"]["action"]
    assert stored is None or isinstance(stored, str)
    assert decode_action(stored) == ACTIONS[name]


def test_invalid_action_text_does_not_break_search():
    assert decode_action("not json") is None


def test_responses_with_the_stored_class_name_are_read():
    client = Mock()
    client.schema.get.return_value = {"classes": [{"class": "Intents"}]}
    query = client.query.get.return_value.with_near_vector.return_value
    query.with_limit.return_value.with_additional.return_value.do.return_value = {
        "data": {"Get": {"Intents": [{
            "intent_id": "greet",
            "_additional": {"distance": 0.0, "certainty": 1.0},
        }]}}
    }
    client.query.aggregate.return_value.with_meta_count.return_value.do.return_value = {
        "data": {"Aggregate": {"Intents": [{"meta": {"count": 3}}]}}
    }

    engine = make_engine(client)
    assert [r.intent_id for r in engine.search(np.ones(384))] == ["greet"]
    assert engine.health_check() == (True, "OK")
    assert IntentLoader(client, "intents").get_stats()["total_intents"] == 3


def searching(nearest, containing):
    """An engine whose vector query answers `nearest` and whose text query `containing`."""
    client = Mock()
    get = client.query.get.return_value
    vectors = get.with_near_vector.return_value.with_limit.return_value.with_additional.return_value
    vectors.do.return_value = vectors.with_where.return_value.do.return_value = {
        "data": {"Get": {"Intents": nearest}}}
    get.with_where.return_value.with_limit.return_value.do.return_value = {
        "data": {"Get": {"Intents": containing}}}
    return make_engine(client), get.with_where


def stored(intent_id, utterances, certainty=None):
    return {"intent_id": intent_id, "utterances": utterances, "reply_template": intent_id,
            "_additional": {"distance": 0.2, "certainty": certainty}}


THANKS = stored("thanks", ["고맙습니다"], 0.90)
HELLO = stored("hello", ["안녕", "반갑습니다"], 0.88)


@pytest.mark.parametrize("nearest", [[THANKS, HELLO], [THANKS], []])
@pytest.mark.parametrize("text", ["반갑습니다", " 반갑습니다. ", "반갑습니다!"])
def test_a_registered_utterance_finds_its_own_intent(nearest, text):
    engine, _ = searching(nearest, [HELLO])
    hits = engine.search(np.ones(384), top_k=5, threshold=0.85, query_text=text)
    assert (hits[0].intent_id, hits[0].score) == ("hello", 1.0)
    assert hits[0].metadata["reply_template"] == "hello"
    assert [h.intent_id for h in hits].count("hello") == 1


def test_top_k_counts_the_registered_intent():
    engine, _ = searching([THANKS], [HELLO])
    hits = engine.search(np.ones(384), top_k=1, threshold=0.85, query_text="반갑습니다")
    assert [h.intent_id for h in hits] == ["hello"]


@pytest.mark.parametrize("text", ["안녕 반갑습니다", "반갑습니다만", "?"])
def test_a_shared_word_is_not_a_registered_utterance(text):
    engine, _ = searching([THANKS, HELLO], [HELLO])
    hits = engine.search(np.ones(384), top_k=5, threshold=0.85, query_text=text)
    assert [(h.intent_id, h.score) for h in hits] == [("thanks", 0.90), ("hello", 0.88)]


def test_without_the_text_only_vectors_are_compared():
    engine, with_where = searching([THANKS, HELLO], [HELLO])
    assert engine.search(np.ones(384))[0].intent_id == "thanks"
    with_where.assert_not_called()


def test_filters_apply_to_the_registered_text_too():
    engine, with_where = searching([THANKS], [])
    only = {"path": ["intent_id"], "operator": "Equal", "valueText": "thanks"}
    engine.search(np.ones(384), filters=only, query_text="반갑습니다")
    where = with_where.call_args[0][0]
    assert where["operator"] == "And" and only in where["operands"]


def test_a_failed_text_query_is_an_error():
    engine, _ = searching([THANKS], None)
    with pytest.raises(RuntimeError):
        engine.search(np.ones(384), query_text="반갑습니다")


@pytest.mark.skipif(
    not os.getenv("WEAVIATE_TEST_URL"), reason="WEAVIATE_TEST_URL not set"
)
def test_round_trip_on_real_server():
    import weaviate

    url = os.environ["WEAVIATE_TEST_URL"]
    host, port = url.rsplit(":", 1)
    # Lower-case first letter like the default; unique so real data is untouched.
    collection = f"intents_test_{uuid.uuid4().hex}"
    loader = IntentLoader(weaviate.Client(url), collection)
    try:
        loader.create_schema()
        intents = [
            {"intent_id": n, "utterances": [n], "reply_template": n, "action": a}
            for n, a in ACTIONS.items()
        ]
        assert loader.index_all(intents, OneHotEmbedder()) == (len(ACTIONS), 0)
        assert loader.get_stats()["total_intents"] == len(ACTIONS)

        engine = VectorSearchEngine(host, int(port), collection)
        assert engine.health_check() == (True, "OK")
        for name, action in ACTIONS.items():
            results = engine.search(OneHotEmbedder().encode(name), threshold=0.85)
            assert [r.intent_id for r in results] == [name]
            assert results[0].metadata["action"] == action
    finally:
        loader.clear_collection()
