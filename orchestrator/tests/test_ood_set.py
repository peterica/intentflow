"""Utterances written blind to the rules of issue #27 (docs/PHASE7_UNCONFIRMED_ACTIONS.md)."""

import re

import pytest

from orchestrator import edge_policy
from orchestrator.edge_contract import EdgeQueryRequest
from orchestrator.eval import run_eval, stub_engine

ROWS = run_eval.load_golden(run_eval.EVAL_DIR / "issue27_ood_set.jsonl")

# What the frozen rules miss with the stub LLM. The rules were not changed after this was
# seen. Do not add a rule for a single row here: write a new set to measure it.
KNOWN_MISSES = {
    # Two commands sent as low_confidence, one of them lost by the LLM.
    "ood001", "ood002", "ood003", "ood004", "ood006",
    # "한 곡 재생해줘": 곡 is not a media word.
    "ood016",
}


def test_ood_rows_are_valid_requests():
    assert len(ROWS) == len({row["id"] for row in ROWS}) == 30
    for row in ROWS:
        fields = {k: v for k, v in row.items() if k in EdgeQueryRequest.model_fields}
        EdgeQueryRequest(schema_version="1.0", request_id=stub_engine.stable_uuid4("x"),
                         session_id=stub_engine.SESSION_ID, **fields)


def test_ood_utterances_are_not_in_the_golden_set_or_the_prompt():
    seen = {row["utterance"] for row in run_eval.load_golden()}
    seen |= set(re.findall(r"^입력: (.+)$", edge_policy.LLM_SYSTEM_PROMPT, re.MULTILINE))
    assert not seen & {row["utterance"] for row in ROWS}


@pytest.mark.parametrize("reason,misses", [
    ("low_confidence", KNOWN_MISSES),
    ("complex", {"ood016"}),  # the reason the contract gives for two commands
])
def test_ood_misses_are_the_known_ones(reason, misses):
    rows = [{**row, "escalation_reason": reason} if row["category"] == "complex" else row
            for row in ROWS]
    results = run_eval.run(rows, "after")["results"]
    assert {r["id"] for r in results if not r["passed"]} == misses
    assert not any(r["judge_problems"] for r in results)
