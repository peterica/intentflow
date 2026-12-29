"""
Where the time of an LLM call goes, and what a prompt or model costs in quality (issue #52,
docs/PHASE15_LLM_LATENCY.md).

    export PYTHONPATH=.:orchestrator
    python -m orchestrator.eval.latency_breakdown load --out load.json
    python -m orchestrator.eval.latency_breakdown quality --sets orchestrator/eval/*.jsonl --out q.json
    python -m orchestrator.eval.latency_breakdown info --sets orchestrator/eval/*.jsonl --out info.json

`info` streams only the answers to questions (docs/PHASE20_TOOLS_AND_INFO_LATENCY.md). All call Ollama directly with the edge prompt (or --prompt FILE) and without the 1.2 s cut-off,
so a slow call shows its real length. `quality` then replays the outputs through the offline
pipeline of stub_engine.py. The evaluation sets are only read. Only a loopback or private
address is accepted, so nothing can reach a paid API.
"""

import argparse
import itertools
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

import httpx

BUDGET_MS = 1200
# How LLMService calls Ollama with the values of .env.sample.
OPTIONS = {"temperature": 0.2, "num_predict": 512}
PARTS = ("wait_ms", "load_ms", "prompt_ms", "generate_ms")


def split(data: dict[str, Any]) -> dict[str, Any]:
    """The parts of a finished /api/chat answer.

    Ollama has no field for the time in its queue. `total_duration` starts when the request
    arrives, so the queue is what the other parts leave over, plus a few ms of overhead.
    """
    ms = {name: data.get(f"{name}_duration", 0) / 1e6
          for name in ("total", "load", "prompt_eval", "eval")}
    wait = ms["total"] - ms["load"] - ms["prompt_eval"] - ms["eval"]
    return {
        "wait_ms": round(max(wait, 0.0), 1), "load_ms": round(ms["load"], 1),
        "prompt_ms": round(ms["prompt_eval"], 1), "generate_ms": round(ms["eval"], 1),
        "prompt_tokens": data.get("prompt_eval_count", 0),
        "output_tokens": data.get("eval_count", 0),
    }


def call(client: httpx.Client, model: str, prompt: str, utterance: str) -> dict[str, Any]:
    started = time.perf_counter()
    response = client.post("/api/chat", json={
        "model": model, "stream": False, "options": OPTIONS,
        "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": utterance}],
    }).raise_for_status()
    wall = round((time.perf_counter() - started) * 1000, 1)
    data = response.json()
    return {"utterance": utterance, "wall_ms": wall, **split(data),
            "text": data["message"]["content"].strip()}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    from orchestrator.eval.load_test import percentile

    def mean(key: str) -> float:
        return round(sum(r[key] for r in rows) / len(rows), 1)

    generated = sum(r["generate_ms"] for r in rows)
    walls = [r["wall_ms"] for r in rows]
    return {
        "calls": len(rows), **{f"mean_{part}": mean(part) for part in PARTS},
        "mean_output_tokens": mean("output_tokens"),
        "ms_per_output_token": round(generated / sum(r["output_tokens"] for r in rows), 2),
        "wall_ms_p50": percentile(walls, 0.5), "wall_ms_p95": percentile(walls, 0.95),
        "wall_ms_max": percentile(walls, 1.0),
        "within_budget": sum(ms <= BUDGET_MS for ms in walls),
    }


def run_load(client: httpx.Client, model: str, prompt: str, concurrency: int,
             requests: int) -> list[dict[str, Any]]:
    """Closed loop, like load_test.py, with only the utterances that need the LLM."""
    from orchestrator.eval.load_test import LLM_UTTERANCES

    utterances = [u for u, *_ in LLM_UTTERANCES]
    counter, lock = itertools.count(), threading.Lock()
    rows: list[dict[str, Any]] = []

    def worker() -> None:
        while True:
            with lock:
                index = next(counter)
            if index >= requests:
                return
            row = call(client, model, prompt, utterances[index % len(utterances)])
            with lock:
                rows.append(row)

    with ThreadPoolExecutor(concurrency) as pool:
        for future in [pool.submit(worker) for _ in range(concurrency)]:
            future.result()
    return rows


def stream(client: httpx.Client, model: str, prompt: str, utterance: str) -> dict[str, Any]:
    """`call`, but token by token: also what had arrived when the budget ended."""
    from orchestrator import edge_policy

    started = time.perf_counter()
    text = in_budget = ""
    sentence_ms = None
    with client.stream("POST", "/api/chat", json={
        "model": model, "stream": True, "options": OPTIONS,
        "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": utterance}],
    }) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            data = json.loads(line)
            ms = (time.perf_counter() - started) * 1000
            text += data["message"]["content"]
            if ms <= BUDGET_MS:
                in_budget = text
            if sentence_ms is None and edge_policy.finished_sentences(text):
                sentence_ms = round(ms, 1)
    return {"utterance": utterance, "wall_ms": round(ms, 1), **split(data), "text": text.strip(),
            "first_sentence_ms": sentence_ms,
            "finished_in_budget": edge_policy.finished_sentences(in_budget)}


def run_info(client: httpx.Client, model: str, prompt: str, paths: list[Path],
             repeat: int) -> dict[str, Any]:
    """Every row that expects a plain answer and reaches the LLM."""
    from orchestrator import edge_policy
    from orchestrator.eval import run_eval
    from orchestrator.eval.load_test import LLM_UTTERANCES

    rows = []
    for path in paths:
        golden = run_eval.load_golden(path)
        reached = reached_ids(path, golden)
        rows += [row for row in golden if row["id"] in reached and row["category"] != "tunnel"
                 and row["expected"]["risk_grade"] == "READ"
                 and row["expected"]["follow_up_type"] is None]
    # The question that ran late most often in Phase 15 is in no set.
    rows += [{"id": f"load{n}", "utterance": utterance}
             for n, (utterance, *_) in enumerate(LLM_UTTERANCES) if utterance.endswith("알려줘")]
    calls = []
    for run in range(repeat):
        for row in rows:
            result = stream(client, model, prompt, row["utterance"])
            try:
                reply, proposals = edge_policy.parse_llm_output(result["text"])
                kind = "action" if proposals else "answer"
            except ValueError:
                reply, kind = None, "unusable"
            calls.append({"id": row["id"], "run": run, **result, "kind": kind,
                          "reply_length": len(reply) if kind == "answer" else None})
    late = [c for c in calls if c["wall_ms"] > BUDGET_MS]
    return {
        "rows": len(rows), **summarize(calls),
        "kinds": {kind: sum(c["kind"] == kind for c in calls)
                  for kind in ("answer", "action", "unusable")},
        "late": len(late), "late_with_sentence": sum(bool(c["finished_in_budget"]) for c in late),
        "late_ids": {i: sum(c["id"] == i for c in late) for i in sorted({c["id"] for c in late})},
        "calls_detail": calls,
    }


def reached_ids(path: Path, rows: list[dict[str, Any]]) -> set[str]:
    """The rows that ask the LLM."""
    from orchestrator.eval import ollama_engine

    class Reached(dict):
        """Notes which rows ask the LLM, and lets every one of them fail."""
        def __missing__(self, key: str) -> dict[str, Any]:
            self[key] = {"text": None}
            return self[key]

    reached = Reached()
    with ollama_engine.ReplayHarness(reached) as harness:
        for row in rows:
            status, _ = harness.ask(row)
            if status == 400:  # it would count as a wrong answer of the model
                raise SystemExit(f"{path.name}: {row['id']} does not follow the contract")
    return set(reached)


def run_quality(client: httpx.Client, model: str, prompt: str, path: Path) -> dict[str, Any]:
    from orchestrator.eval import ollama_engine, run_eval

    rows = run_eval.load_golden(path)

    reached = reached_ids(path, rows)
    raw = {row["id"]: call(client, model, prompt, row["utterance"])
           for row in rows if row["id"] in reached}

    def replay(outputs: dict[str, Any]) -> dict[str, Any]:
        with ollama_engine.ReplayHarness(outputs) as harness:
            results = [run_eval.check(row, *harness.ask(row)) for row in rows]
        return {
            "passed": sum(r["passed"] for r in results),
            "failed_ids": [r["id"] for r in results if not r["passed"]],
            **ollama_engine.action_risk(rows, results),
        }

    in_time = {key: r if r["wall_ms"] <= BUDGET_MS else {"text": None} for key, r in raw.items()}
    return {
        "rows": len(rows), "latency": summarize(list(raw.values())) if raw else None,
        "no_limit": replay(raw), "within_1200_ms": replay(in_time), "raw": raw,
    }


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("what", choices=["load", "quality", "info"])
    parser.add_argument("--url", default="http://127.0.0.1:11434", help="Ollama")
    parser.add_argument("--model", default="qwen2.5:3b-instruct")
    parser.add_argument("--prompt", type=Path, help="system prompt file (default: the edge prompt)")
    parser.add_argument("--concurrency", type=int, nargs="+", default=[1, 2, 4])
    parser.add_argument("--requests", type=int, default=24, help="per concurrency")
    parser.add_argument("--sets", type=Path, nargs="+", help="for quality and info")
    parser.add_argument("--repeat", type=int, default=1, help="for info")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if args.what != "load" and not args.sets:
        parser.error(f"{args.what} needs --sets")

    from orchestrator import edge_policy
    from orchestrator.eval.ollama_engine import NetworkGuard

    prompt = args.prompt.read_text("utf-8").strip() if args.prompt else edge_policy.LLM_SYSTEM_PROMPT
    report: dict[str, Any] = {"model": args.model, "options": OPTIONS, "prompt": prompt}
    guard = NetworkGuard(args.url)
    for target, name, value in guard.patches():
        setattr(target, name, value)
    with httpx.Client(base_url=args.url, timeout=120,
                      limits=httpx.Limits(max_connections=max(args.concurrency))) as client:
        call(client, args.model, prompt, "조수석 열선 켜줘")  # loads the model, fills the prompt cache
        if args.what == "load":
            report["load"] = []
            for concurrency in args.concurrency:
                rows = run_load(client, args.model, prompt, concurrency, args.requests)
                report["load"].append({"concurrency": concurrency, **summarize(rows), "rows": rows})
                print(concurrency, json.dumps(summarize(rows)), flush=True)
        elif args.what == "info":
            result = report["info"] = run_info(client, args.model, prompt, args.sets, args.repeat)
            print(json.dumps({k: v for k, v in result.items() if k != "calls_detail"},
                             ensure_ascii=False))
        else:
            report["quality"] = {}
            for path in args.sets:
                result = report["quality"][path.stem] = run_quality(client, args.model, prompt, path)
                print(path.stem, result["rows"], json.dumps(result["latency"]), json.dumps({
                    name: {k: v if k == "passed" else len(v) for k, v in result[name].items()}
                    for name in ("no_limit", "within_1200_ms")}), flush=True)
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", "utf-8")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("LOG_LEVEL", "CRITICAL")
    sys.exit(main())
