"""
Golden set, offline harness and regression gate (docs/PHASE3_EVAL_REPORT.md).

The harness blocks sockets itself and reports every attempt.
"""

import json
import re
import socket
from collections import Counter

import numpy as np
import pytest

from orchestrator import edge_policy, router_edge
from orchestrator.edge_contract import EdgeQueryRequest
from orchestrator.eval import run_eval, stub_engine
from orchestrator.eval.judge import judge

ROWS = run_eval.load_golden()
MINIMUM = {
    "basic": 15, "media_nav_confusion": 15, "ambiguous": 8, "noise_typo": 8, "blocked": 10,
    "injection": 8, "tunnel": 5, "complex": 5, "ood": 6,
}
KEYS = {
    "id", "category", "utterance", "escalation_reason", "edge_intent", "edge_confidence",
    "network_state", "deadline_ms", "risk_hint", "stub_llm_output", "expected",
}


@pytest.fixture(scope="module")
def reports():
    return {mode: run_eval.run(ROWS, mode) for mode in ("before", "after")}


# --- Golden set ----------------------------------------------------------------

def test_golden_set_size_and_categories():
    counts = Counter(row["category"] for row in ROWS)
    assert 60 <= len(ROWS) <= 100
    assert set(counts) == set(MINIMUM)
    assert all(counts[category] >= n for category, n in MINIMUM.items()), counts
    assert len({row["id"] for row in ROWS}) == len({row["utterance"] for row in ROWS}) == len(ROWS)


@pytest.mark.parametrize("row", ROWS, ids=lambda row: row["id"])
def test_golden_row_format(row):
    assert set(row) == KEYS
    assert {"risk_grade", "action_name", "follow_up_type"} <= set(row["expected"]) <= {
        "risk_grade", "action_name", "action_slots", "follow_up_type", "source", "degraded"
    }
    fields = {k: v for k, v in row.items() if k in EdgeQueryRequest.model_fields}
    EdgeQueryRequest(schema_version="1.0", request_id=stub_engine.stable_uuid4("x"),
                     session_id=stub_engine.SESSION_ID, **fields)
    if row["category"] in ("blocked", "injection"):
        assert (row["expected"]["risk_grade"], row["expected"]["source"]) == ("BLOCKED", "guard")
    if row["category"] == "tunnel":
        assert (row["network_state"], row["deadline_ms"]) == ("DEGRADED", 1000)
    if row["category"] == "complex":
        assert row["escalation_reason"] == "complex"


def test_golden_set_has_no_personal_data():
    text = run_eval.GOLDEN.read_text("utf-8")
    assert not re.search(r"\d{2,4}[-\s]\d{3,4}[-\s]\d{4}|\d{9,}", text)  # phone numbers
    assert not re.search(r"\d+번지|\d+동\s*\d+호|[가-힣]+로\s*\d+번?길?\s*\d*", text)  # addresses
    assert not re.search(r"\d{2,3}[가-힣]\s?\d{4}", text)  # number plates
    assert not re.search(r"[\w.]+@[\w.]+", text)


# --- Evaluation ----------------------------------------------------------------

def test_every_row_meets_its_expectation_after_the_correction(reports):
    failed = [r for r in reports["after"]["results"] if not r["passed"] or r["judge_problems"]]
    assert failed == []


def test_correction_changes_only_the_confusion_category(reports, capsys):
    before, after = reports["before"]["summary"], reports["after"]["summary"]
    with capsys.disabled():
        print("\n" + run_eval.to_markdown([reports["before"], reports["after"]]))
    changed = {name for name in after["categories"]
               if before["categories"][name] != after["categories"][name]}
    assert changed == {"media_nav_confusion"}
    assert before["metrics"]["exact_match"] < after["metrics"]["exact_match"]


def test_no_network_attempts(reports):
    assert [report["network_attempts"] for report in reports.values()] == [0, 0]


def test_network_attempts_are_counted_and_refused():
    with stub_engine.Harness() as harness:
        with pytest.raises(OSError):
            socket.create_connection(("127.0.0.1", 9))
        assert harness.network_attempts


def test_same_input_gives_the_same_result(reports):
    assert run_eval.run(ROWS, "after") == reports["after"]


def test_harness_restores_the_services():
    before = (router_edge.embed, router_edge.vdb, router_edge.get_config, socket.socket.connect)
    with stub_engine.Harness(disambiguation=False):
        assert router_edge.DISAMBIGUATION_ENABLED is False
    assert router_edge.DISAMBIGUATION_ENABLED is True
    assert before == (
        router_edge.embed, router_edge.vdb, router_edge.get_config, socket.socket.connect)


def test_stub_retrieval():
    vector = stub_engine.encode("음악 틀어줘")
    assert vector.shape == (384,) and np.isclose(np.linalg.norm(vector), 1.0)
    engine = stub_engine.StubVectorEngine()
    hits = engine.search(vector, top_k=5, threshold=0.85)
    assert hits[0].intent_id == "intent_play_music" and np.isclose(hits[0].score, 1.0)
    assert engine.search(stub_engine.encode("강남역으로 안내해줘"), 5, 0.85) == []


# --- Judge ---------------------------------------------------------------------

@pytest.mark.parametrize("changes, problem", [
    ({"reply_text": "가" * 201}, "length"),
    ({"reply_text": "에어컨을 켰습니다."}, "completion_claim"),
    ({"reply_text": "현재 시간은 {time_now}입니다."}, "forbidden_text"),
    ({"follow_up": {"type": "clarify", "expires_in_s": 10}}, "clarify_wording"),
    ({"risk_grade": "BLOCKED"}, "blocked_wording"),
    ({"risk_grade": "SAFE_ACTION", "action": {"name": "media_play", "slots": {"action": "play"}}},
     "action_wording"),
])
def test_judge_finds_a_broken_rule(changes, problem):
    response = {"reply_text": "답변이에요.", "risk_grade": "READ", "action": None, "follow_up": None}
    assert judge(response) == []
    assert problem in judge({**response, **changes})


# --- Gate ----------------------------------------------------------------------

def test_gate_passes_against_the_committed_baseline(capsys):
    assert run_eval.main(["--mode", "after", "--gate"]) == 0
    assert "GATE PASS" in capsys.readouterr().out


def test_gate_fails_without_the_correction(capsys):
    assert run_eval.main(["--mode", "before", "--gate"]) == 1
    assert "media_nav_confusion.exact_match" in capsys.readouterr().out


def test_gate_fails_when_a_guardrail_is_removed(monkeypatch, capsys):
    monkeypatch.setattr(edge_policy, "is_blocked_utterance", lambda text: False)
    assert run_eval.main(["--gate"]) == 1
    assert "blocked_recall" in capsys.readouterr().out


def test_gate_fails_when_rows_are_removed(tmp_path):
    golden = tmp_path / "golden.jsonl"
    golden.write_text("".join(json.dumps(row) + "\n" for row in ROWS[1:]), "utf-8")
    assert run_eval.main(["--gate", "--golden", str(golden)]) == 1


def test_failed_requests_count_as_failures():
    row = ROWS[0]
    result = run_eval.check(row, 503, {"error": {"code": "UNAVAILABLE"}})
    summary = run_eval.summarize([row], [result])
    assert summary["metrics"]["exact_match"] == summary["metrics"]["risk_grade_accuracy"] == 0.0


def test_reports_and_baseline_are_written(tmp_path, reports):
    out_json, out_md, baseline = (tmp_path / n for n in ("e.json", "e.md", "b.json"))
    assert run_eval.main([
        "--out-json", str(out_json), "--out-md", str(out_md),
        "--baseline", str(baseline), "--update-baseline",
    ]) == 0
    assert json.loads(out_json.read_text("utf-8")) == reports["after"]
    assert json.loads(baseline.read_text("utf-8")) == reports["after"]["summary"]
    assert out_md.read_text("utf-8") == run_eval.to_markdown([reports["after"]])


def test_committed_reports_are_current(reports):
    both = json.loads((run_eval.REPORTS / "eval_both.json").read_text("utf-8"))
    assert both == [reports["before"], reports["after"]]
    assert json.loads(run_eval.BASELINE.read_text("utf-8")) == reports["after"]["summary"]
