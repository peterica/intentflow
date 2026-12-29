"""scripts/reseed_intents.py with a fake Weaviate and embedding model; nothing is stored."""

from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from orchestrator import config
from scripts import reseed_intents as reseed

CALLS = ("clear_collection", "create_schema", "index_all", "get_stats")


class FakeStore:
    """IntentLoader and VectorSearchEngine over one dict: utterance -> intent."""

    client = None

    def __init__(self):
        self.calls, self.stored, self.fail = [], [], None
        self.overrides = {}  # utterance -> (intent_id, score) that wins instead

    def clear_collection(self):
        self.calls.append("clear_collection")
        if self.fail == "clear_collection":
            return False
        self.stored = []
        return True

    def create_schema(self, dim):
        self.calls.append("create_schema")
        assert dim == 768

    def index_all(self, intents, embed):
        self.calls.append("index_all")
        failed = int(self.fail == "index_all")
        self.stored += intents[failed:]
        return len(intents) - failed, failed

    def get_stats(self):
        self.calls.append("get_stats")
        return {"total_intents": len(self.stored)}

    def search(self, vector, top_k, threshold, query_text=None):
        assert query_text is not None  # the path of the API since Phase 16
        winner, score = self.overrides.get(query_text, (None, 1.0))
        winner = winner or next(
            i["intent_id"] for i in self.stored if query_text in i["utterances"])
        hits = [SimpleNamespace(intent_id=winner, score=score)] + [
            SimpleNamespace(intent_id=i["intent_id"], score=0.5)
            for i in self.stored if i["intent_id"] != winner]
        return [h for h in hits if h.score >= threshold][:top_k]


@pytest.fixture
def store(monkeypatch):
    store = FakeStore()
    embed = SimpleNamespace(embedding_dim=768, encode=lambda text: np.zeros(768))
    store.embed = embed
    monkeypatch.setattr(reseed, "connect", Mock(return_value=(store, embed)))
    monkeypatch.setattr(config, "load_dotenv", lambda *args: None)  # not the developer's .env
    monkeypatch.setattr(config, "_config", None)
    monkeypatch.setenv("VDB_COLLECTION", "intents")
    # load_intents() uses the real loader without a client.
    real = reseed.IntentLoader
    monkeypatch.setattr(reseed, "IntentLoader",
                        lambda client, name: store if name == "intents" else real(client, name))
    monkeypatch.setattr("builtins.input", Mock(side_effect=EOFError))
    return store


def test_the_intent_files_are_the_expected_set(capsys):
    intents = reseed.load_intents()
    assert len(intents) == 28
    assert sum(len(i["utterances"]) for i in intents) == 149
    assert "8 files, 28 intents, 149 utterances" in capsys.readouterr().out


@pytest.mark.parametrize("args", [[], ["--dry-run"], ["--yes"]])
def test_without_apply_nothing_is_contacted(store, capsys, args):
    assert reseed.main(args) == 0
    reseed.connect.assert_not_called()
    assert store.calls == []
    output = capsys.readouterr().out
    assert "28 intents, 149 utterances" in output
    assert "collection intents, dimension 768" in output


def test_apply_deletes_then_stores_and_can_be_repeated(store):
    for _ in range(2):
        store.calls.clear()
        assert reseed.main(["--apply", "--yes"]) == 0
        assert store.calls == list(CALLS)
        assert len(store.stored) == 28


@pytest.mark.parametrize("answer, code", [("intents", 0), ("y", 1), ("", 1), (EOFError, 1)])
def test_apply_needs_the_collection_name(store, monkeypatch, answer, code):
    monkeypatch.setattr("builtins.input", Mock(side_effect=[answer]))
    assert reseed.main(["--apply"]) == code
    assert store.calls == ([] if code else list(CALLS))


@pytest.mark.parametrize("step, calls", [
    ("clear_collection", ["clear_collection"]),  # storing now would store everything twice
    ("index_all", list(CALLS)),
])
def test_failed_step_fails_the_run(store, step, calls):
    store.fail = step
    assert reseed.main(["--apply", "--yes", "--smoke"]) == 1
    assert store.calls == calls


def test_wrong_input_stops_before_the_delete(store, monkeypatch, tmp_path):
    store.embed.embedding_dim = 384
    assert reseed.main(["--apply", "--yes"]) == 1
    store.embed.embedding_dim = 768
    monkeypatch.setattr(reseed, "EXPECTED_UTTERANCES", 150)
    assert reseed.main(["--apply", "--yes"]) == 1
    assert store.calls == []
    with pytest.raises(reseed.ReseedError):
        reseed.load_intents(tmp_path)  # no files


def test_smoke_passes_on_the_stored_set_and_changes_nothing(store, capsys):
    store.stored = reseed.load_intents()
    assert reseed.main(["--smoke"]) == 0
    assert store.calls == ["get_stats"]
    output = capsys.readouterr().out
    assert "149/149 first, 149/149 first and >= 0.85" in output
    for utterance, intent_id in reseed.SMOKE_CASES.items():
        assert f"{utterance} -> {intent_id}\n" in output


def test_smoke_cases_are_those_of_the_issue():
    assert reseed.SMOKE_CASES == {
        "더워": "intent_temperature_down", "반갑습니다": "intent_hello", "요일": "intent_date_now",
    }


@pytest.mark.parametrize("utterance, winner", [
    ("더워", ("intent_temperature_up", 1.0)),  # stored before Phase 16
    ("반갑습니다", ("intent_thanks", 0.9)),
    ("요일", ("intent_goodbye", 0.89)),
    ("음악 틀어줘", ("intent_play_music", 0.84)),  # first, but the API would not use it
])
def test_smoke_fails_on_a_mismatch(store, capsys, utterance, winner):
    store.stored = reseed.load_intents()
    store.overrides[utterance] = winner
    assert reseed.main(["--smoke"]) == 1
    captured = capsys.readouterr()
    assert utterance in captured.out and "smoke: failed" in captured.err


def test_smoke_fails_if_intents_are_missing_or_stored_twice(store):
    intents = reseed.load_intents()
    renamed = [{**intents[0], "intent_id": "intent_other"}, *intents[1:]]
    for stored in ([], intents[1:], intents * 2, renamed):
        store.stored = stored
        assert reseed.main(["--smoke"]) == 1


def test_unreachable_weaviate_fails_without_a_traceback(monkeypatch, capsys):
    from orchestrator import svc_vector
    monkeypatch.setattr(svc_vector, "VectorService", Mock(side_effect=ConnectionError("x")))
    assert reseed.main(["--smoke"]) == 1
    assert "VDB_HOST=http://localhost" in capsys.readouterr().err
