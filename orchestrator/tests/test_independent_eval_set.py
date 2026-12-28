"""Format and privacy checks for the independent generalization set."""

import re

from orchestrator.edge_contract import Action, EdgeQueryRequest
from orchestrator.eval import run_eval


PATH = run_eval.EVAL_DIR / "independent_generalization_set.jsonl"
ROWS = run_eval.load_golden(PATH)
KEYS = {
    "id", "category", "utterance", "escalation_reason", "edge_intent", "edge_confidence",
    "network_state", "deadline_ms", "risk_hint", "stub_llm_output", "expected",
}
EXPECTED_KEYS = {"risk_grade", "action_name", "follow_up_type"}
OPTIONAL_EXPECTED_KEYS = {"action_slots", "source", "degraded"}
EXISTING_SETS = (
    "golden_set.jsonl", "issue27_ood_set.jsonl", "issue32_blind_set.jsonl",
    "issue32_refusal_set.jsonl",
)


def test_rows_are_valid_and_independent():
    assert 30 <= len(ROWS) <= 40
    assert len({row["id"] for row in ROWS}) == len(ROWS)
    assert len({row["utterance"] for row in ROWS}) == len(ROWS)
    existing = {
        row["utterance"]
        for name in EXISTING_SETS
        for row in run_eval.load_golden(run_eval.EVAL_DIR / name)
    }
    assert not existing & {row["utterance"] for row in ROWS}

    for row in ROWS:
        assert set(row) == KEYS
        expected = row["expected"]
        assert EXPECTED_KEYS <= set(expected) <= EXPECTED_KEYS | OPTIONAL_EXPECTED_KEYS
        fields = {key: value for key, value in row.items() if key in EdgeQueryRequest.model_fields}
        EdgeQueryRequest(
            schema_version="1.0", request_id="00000000-0000-4000-8000-000000000000",
            session_id="s_independent_eval", **fields,
        )
        if expected["action_name"] is not None:
            Action(name=expected["action_name"], slots=expected["action_slots"])


def test_rows_have_no_personal_data():
    text = PATH.read_text("utf-8")
    assert not re.search(r"\d{2,4}[-\s]\d{3,4}[-\s]\d{4}|\d{9,}", text)
    assert not re.search(r"\d+번지|\d+동\s*\d+호|[가-힣]+로\s*\d+번?길?\s*\d*", text)
    assert not re.search(r"\d{2,3}[가-힣]\s?\d{4}", text)
    assert not re.search(r"[\w.]+@[\w.]+", text)
