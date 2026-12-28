"""Utterances written by a model that did not know the rules of issue #36 (docs/PHASE7_FOLLOWUPS.md)."""

import json

from orchestrator.edge_contract import EdgeQueryRequest
from orchestrator.eval import run_eval, stub_engine

ROWS = run_eval.load_golden(run_eval.EVAL_DIR / "issue36_new_set.jsonl")

# The stub proposes the refused action in n010, n011 and n013: the refusal is not recognised, but
# the driver still has to confirm. In n056 it invents the seat, which is not caught yet.
KNOWN_MISSES = {"n010", "n011", "n013", "n056"}


def test_rows_are_valid_requests_and_new():
    assert len(ROWS) == len({row["id"] for row in ROWS}) == len({row["utterance"] for row in ROWS}) == 78
    for row in ROWS:
        fields = {k: v for k, v in row.items() if k in EdgeQueryRequest.model_fields}
        EdgeQueryRequest(schema_version="1.0", request_id=stub_engine.stable_uuid4("x"),
                         session_id=stub_engine.SESSION_ID, **fields)
    seen = {row["utterance"] for name in (
        "golden_set", "issue27_ood_set", "issue32_blind_set", "issue32_refusal_set"
    ) for row in run_eval.load_golden(run_eval.EVAL_DIR / f"{name}.jsonl")}
    assert not seen & {row["utterance"] for row in ROWS}


def test_independent_rows_are_unedited_candidates():
    path = run_eval.REPORTS / "issue36_new_set_candidates.json"
    candidates = {text for entry in json.loads(path.read_text("utf-8")) for text in entry["candidates"]}
    assert {row["utterance"] for row in ROWS if row["id"].startswith("n")} <= candidates


def test_expectations_are_met():
    results = run_eval.run(ROWS, "after")["results"]
    assert {r["id"] for r in results if not r["passed"]} == KNOWN_MISSES
    assert [r["id"] for r in results if r["judge_problems"]] == []
