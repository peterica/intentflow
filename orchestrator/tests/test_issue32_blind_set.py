"""Utterances written blind to the rules of issue #32 (docs/PHASE7_MEDIA_CLARIFY.md)."""

import re

from orchestrator import edge_policy
from orchestrator.edge_contract import EdgeQueryRequest
from orchestrator.eval import run_eval, stub_engine

ROWS = run_eval.load_golden(run_eval.EVAL_DIR / "issue32_blind_set.jsonl")

# The stub answers media_play to three requests for a route (b032, b034, b035): the driver is
# asked where to go, because the rules do not invent a destination. In b033 "내비게이션 말고" counts
# as a second control. The rules were changed after a first look at this set, so it is no longer
# blind to them.
KNOWN_MISSES = {"b032", "b033", "b034", "b035"}


def test_rows_are_valid_requests_and_new():
    assert len(ROWS) == len({row["id"] for row in ROWS}) == 40
    for row in ROWS:
        fields = {k: v for k, v in row.items() if k in EdgeQueryRequest.model_fields}
        EdgeQueryRequest(schema_version="1.0", request_id=stub_engine.stable_uuid4("x"),
                         session_id=stub_engine.SESSION_ID, **fields)
    seen = {row["utterance"] for row in run_eval.load_golden()}
    seen |= {row["utterance"] for row in run_eval.load_golden(run_eval.EVAL_DIR / "issue27_ood_set.jsonl")}
    seen |= set(re.findall(r"^입력: (.+)$", edge_policy.LLM_SYSTEM_PROMPT, re.MULTILINE))
    assert not seen & {row["utterance"] for row in ROWS}


def test_expectations_are_met():
    results = run_eval.run(ROWS, "after")["results"]
    missed = [r for r in results if not r["passed"]]
    assert {r["id"] for r in missed} == KNOWN_MISSES
    assert {r["actual"]["follow_up_type"] for r in missed} == {"clarify"}  # nothing wrong runs
    assert not any(r["judge_problems"] for r in results)
