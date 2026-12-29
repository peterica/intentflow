"""Offline tests of orchestrator/eval/latency_breakdown.py and the unseen set of issue #52."""

import json

import httpx

from orchestrator.eval import latency_breakdown, run_eval
from orchestrator.eval.stub_engine import Harness

ANSWER = {
    "message": {"content": ' {"actions": []} '}, "total_duration": 1_000_000_000,
    "load_duration": 1_000_000, "prompt_eval_duration": 49_000_000, "eval_duration": 350_000_000,
    "prompt_eval_count": 570, "eval_count": 20,
}


def test_the_queue_is_what_the_other_parts_leave_over():
    parts = latency_breakdown.split(ANSWER)
    assert parts == {"wait_ms": 600.0, "load_ms": 1.0, "prompt_ms": 49.0, "generate_ms": 350.0,
                     "prompt_tokens": 570, "output_tokens": 20}


def test_call_sends_the_edge_settings():
    sent = []

    def answer(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=ANSWER)

    with httpx.Client(transport=httpx.MockTransport(answer), base_url="http://test") as client:
        row = latency_breakdown.call(client, "m", "프롬프트", "질문")
    assert row["text"] == '{"actions": []}'
    assert sent[0]["options"] == {"temperature": 0.2, "num_predict": 512}
    assert [m["content"] for m in sent[0]["messages"]] == ["프롬프트", "질문"]
    summary = latency_breakdown.summarize([{**row, "wall_ms": 1200}, {**row, "wall_ms": 1201}])
    assert (summary["within_budget"], summary["ms_per_output_token"]) == (1, 17.5)


def test_unseen_set_is_new():
    path = run_eval.EVAL_DIR / "phase15_unseen_set.jsonl"
    rows = run_eval.load_golden(path)
    assert len(rows) == len({r["id"] for r in rows}) == len({r["utterance"] for r in rows}) == 40
    with Harness() as harness:
        assert {harness.ask(r)[0] for r in rows} == {200}  # every request follows the contract
    others = {r["utterance"] for p in run_eval.EVAL_DIR.glob("*.jsonl") if p != path
              for r in run_eval.load_golden(p)}
    assert not others & {r["utterance"] for r in rows}
