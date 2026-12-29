"""Offline tests of orchestrator/eval/intent_coverage.py and of the files it reads."""

from collections import Counter

import yaml

from orchestrator.eval import intent_coverage
from orchestrator.vector_search import normalize_utterance

HELD_OUT = intent_coverage.INTENTS_DIR.parent / "eval" / "phase14_held_out_utterances.yaml"
HELD_OUT_PHASE20 = HELD_OUT.with_name("phase20_held_out_utterances.yaml")


def load(path):
    return yaml.safe_load(path.read_text("utf-8"))["items"]


def stored():
    return [i for path in sorted(intent_coverage.INTENTS_DIR.glob("*.yaml")) for i in load(path)]


def test_summary_separates_a_wrong_intent_from_a_low_score():
    rows = [{"rank": 1, "score": 0.85}, {"rank": 1, "score": 0.8499}, {"rank": 2, "score": 0.9}]
    assert intent_coverage.summarize(rows) == {
        "utterances": 3, "first": 2, "first_and_above": 1, "wrong": rows[2:], "below": rows[1:2],
    }


def test_no_utterance_is_registered_twice():
    counts = Counter(normalize_utterance(u) for intent in stored() for u in intent["utterances"])
    assert [u for u, n in counts.items() if n > 1] == []


def test_hot_is_not_a_request_for_more_heat():
    intents = {i["intent_id"]: i["utterances"] for i in stored()}
    assert "더워" not in intents["intent_temperature_up"]
    assert "더워" in intents["intent_temperature_down"]  # without it, intent_temperature answers


def test_held_out_utterances_cover_every_intent_and_are_not_registered():
    held_out, intents = [*load(HELD_OUT), *load(HELD_OUT_PHASE20)], stored()
    assert {i["intent_id"] for i in held_out} == {i["intent_id"] for i in intents}
    registered = {u for i in intents for u in i["utterances"]}
    assert not registered & {u for i in held_out for u in i["utterances"]}


def test_without_weaviate_it_is_skipped(monkeypatch, capsys):
    monkeypatch.delenv("WEAVIATE_TEST_URL", raising=False)
    assert intent_coverage.main([]) == 0
    assert "Skipped" in capsys.readouterr().err
