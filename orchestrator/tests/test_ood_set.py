"""Utterances written blind to the rules of issue #27 (docs/PHASE7_UNCONFIRMED_ACTIONS.md)."""

import re

import pytest

from orchestrator import edge_policy
from orchestrator.edge_contract import EdgeQueryRequest
from orchestrator.eval import run_eval, stub_engine

ROWS = run_eval.load_golden(run_eval.EVAL_DIR / "issue27_ood_set.jsonl")

# "한 곡 재생해줘": 곡 is not a media word, so it stays a destination to confirm. The rules for
# two commands were written after a review of this set, so it is no longer blind to them.
KNOWN_MISSES = {"ood016"}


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


@pytest.mark.parametrize("reason", ["low_confidence", "unknown", "complex"])
def test_ood_expectations_are_met_whatever_reason_the_edge_sends(reason):
    changes = {"escalation_reason": reason}
    if reason == "unknown":  # required by the contract
        changes["edge_intent"] = "unknown"
    rows = [{**row, **changes} if row["category"] == "complex" else row
            for row in ROWS]
    results = run_eval.run(rows, "after")["results"]
    assert {r["id"] for r in results if not r["passed"]} == KNOWN_MISSES
    assert not any(r["judge_problems"] for r in results)
