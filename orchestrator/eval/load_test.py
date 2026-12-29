"""
Concurrent load on a running POST /v1/edge/query (issue #47, docs/PHASE13_LOAD_TEST.md).

    EDGE_API_KEYS=... python -m orchestrator.eval.load_test --out load.json

Closed loop: N workers each send their next request as soon as the previous one is answered.
With --burst, N requests that all need the LLM arrive at once, and the next N only after all of
them are answered. An immediate fallback does not bring more requests there, as it does in the
closed loop, so --burst shows how many of N drivers get an answer.
It only talks to the API (and, with --weaviate-url, reads the Weaviate version), so what is
real and what is a stub depends on that server. It refuses a server with a paid LLM provider.
"""

import argparse
import itertools
import json
import math
import os
import platform
import re
import subprocess
import sys
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import httpx
from prometheus_client.parser import text_string_to_metric_families

BUDGET_MS = 1200
STAGE_BUDGET_S = {"embed": 0.15, "search": 0.15, "llm": 1.2}
FREE_LLM_BACKENDS = ("ollama", "claude-cli")  # the edge route replaces claude-cli with Ollama

# utterance, escalation_reason, edge_intent. The first is also the warm-up: it has to pass
# embedding, search and the LLM. One in four matches a stored intent and needs no LLM.
UTTERANCES = [
    ("타이어 공기압은 얼마가 적당해", "unknown", "unknown"),
    ("에어컨 22도로 맞춰줘", "low_confidence", "aircon_set"),
    ("운전석 열선 켜줘", "low_confidence", "seat_heat"),
    ("음악 틀어줘", "low_confidence", "media_play"),
    ("비 오는 날 운전할 때 주의할 점 알려줘", "unknown", "unknown"),
    ("시청으로 안내해줘", "low_confidence", "nav_destination"),
    ("엄마한테 전화해줘", "low_confidence", "phone_call"),
    ("지금 몇 시야", "unknown", "unknown"),
]
STORED = ("음악 틀어줘", "지금 몇 시야")  # answered by a stored intent
LLM_UTTERANCES = [u for u in UTTERANCES if u[0] not in STORED]


def payload(index: int, deadline_ms: int = 2000, utterances: Optional[list] = None) -> dict[str, Any]:
    utterances = utterances or UTTERANCES
    utterance, reason, intent = utterances[index % len(utterances)]
    return {
        "schema_version": "1.0", "request_id": str(uuid.uuid4()),
        "session_id": f"load_{uuid.uuid4().hex[:12]}", "utterance": utterance,
        "escalation_reason": reason, "edge_intent": intent, "edge_confidence": 0.4,
        "network_state": "ONLINE", "deadline_ms": deadline_ms,
    }


def percentile(values: list[float], p: float) -> Optional[float]:
    """Nearest rank, as in ollama_engine."""
    ordered = sorted(values)
    return round(ordered[math.ceil(p * len(ordered)) - 1], 1) if ordered else None


def send(client: httpx.Client, body: dict[str, Any]) -> dict[str, Any]:
    started = time.perf_counter()
    row = {"utterance": body["utterance"], "status": None, "code": None, "source": None,
           "degraded": None, "latency_ms": None}
    try:
        response = client.post("/v1/edge/query", json=body)
        row["status"] = response.status_code
        data = response.json()
        if response.status_code == 200:
            row.update({k: data[k] for k in ("source", "degraded", "latency_ms")})
        else:
            row["code"] = data["error"]["code"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        row["code"] = f"CLIENT_{type(e).__name__}"
    row["wall_ms"] = round((time.perf_counter() - started) * 1000, 1)
    return row


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Ratios are over all requests, so an error is also a miss of the budget."""
    total = len(rows)
    answered = [r for r in rows if r["status"] == 200]
    latencies = [r["latency_ms"] for r in answered]
    errors = Counter(f"{r['status'] or '-'} {r['code']}" for r in rows if r["status"] != 200)

    def ratio(count: int) -> Optional[float]:
        return round(count / total, 4) if total else None

    return {
        "requests": total,
        "latency_ms_p50": percentile(latencies, 0.5),
        "latency_ms_p95": percentile(latencies, 0.95),
        "latency_ms_max": percentile(latencies, 1.0),
        "wall_ms_p50": percentile([r["wall_ms"] for r in rows], 0.5),
        "wall_ms_p95": percentile([r["wall_ms"] for r in rows], 0.95),
        "within_budget": ratio(sum(ms <= BUDGET_MS for ms in latencies)),
        "degraded": ratio(sum(r["degraded"] for r in answered)),
        "errors": ratio(total - len(answered)),
        "errors_by_code": dict(sorted(errors.items())),
        "sources": dict(sorted(Counter(r["source"] for r in answered).items())),
    }


def edge_samples(text: str) -> dict[str, float]:
    """The edge_* samples of GET /metrics as {'name{label="value"}': value}."""
    samples = {}
    for family in text_string_to_metric_families(text):
        for sample in family.samples:
            if sample.name.startswith("edge_") and not sample.name.endswith("_created"):
                labels = ",".join(f'{k}="{v}"' for k, v in sorted(sample.labels.items()))
                samples[f"{sample.name}{{{labels}}}"] = sample.value
    return samples


def stage_summary(before: dict[str, float], after: dict[str, float]) -> dict[str, Any]:
    """Count, mean and share within budget of each stage between two snapshots.

    Every budget is a bucket boundary, so the share is exact. A percentile would not be.
    """
    def delta(key: str) -> float:
        return after.get(key, 0.0) - before.get(key, 0.0)

    name, result = "edge_stage_duration_seconds", {}
    for stage, budget in STAGE_BUDGET_S.items():
        count = delta(f'{name}_count{{stage="{stage}"}}')
        if count:
            within = delta(f'{name}_bucket{{le="{budget}",stage="{stage}"}}')
            result[stage] = {
                "count": int(count),
                "mean_ms": round(delta(f'{name}_sum{{stage="{stage}"}}') / count * 1000, 1),
                "budget_ms": round(budget * 1000),
                "within_budget": round(within / count, 4),
            }
    return result


def warm_up(client: httpx.Client, limit_s: float) -> dict[str, Any]:
    """Repeat one request until embedding, search and the LLM have all answered it."""
    started, attempts = time.perf_counter(), []
    while True:
        attempts.append(send(client, payload(0)))
        warm = attempts[-1]["source"] == "llm" and not attempts[-1]["degraded"]
        if warm or time.perf_counter() - started > limit_s:
            return {"warm": warm, "attempts": attempts}
        time.sleep(1)


def burst_summary(rows: list[dict[str, Any]], size: int) -> dict[str, Any]:
    """Answers of the LLM per burst, and how long the drivers without one waited."""
    answers = Counter(r["burst"] for r in rows if r["source"] == "llm")
    bursts = {r["burst"] for r in rows}
    return {
        "bursts": len(bursts), "llm_answers": sum(answers.values()),
        "llm_answers_in_budget": sum(
            r["source"] == "llm" and r["latency_ms"] <= BUDGET_MS for r in rows),
        "bursts_all_answered": sum(answers[b] == size for b in bursts),
        "fallback_latency_ms_p50": percentile(
            [r["latency_ms"] for r in rows if r["source"] == "default"], 0.5),
    }


def run_burst(client: httpx.Client, size: int, requests: int) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with ThreadPoolExecutor(size) as pool:
        for burst in range(math.ceil(requests / size)):
            bodies = [payload(burst * size + i, utterances=LLM_UTTERANCES) for i in range(size)]
            rows += [{**row, "burst": burst} for row in pool.map(lambda b: send(client, b), bodies)]
            time.sleep(0.3)  # lets Ollama drop the calls that were cut off
    return rows


def run_closed(client: httpx.Client, concurrency: int, requests: int) -> list[dict[str, Any]]:
    counter, lock = itertools.count(), threading.Lock()
    rows: list[dict[str, Any]] = []

    def worker() -> None:
        while True:
            with lock:
                index = next(counter)
            if index >= requests:
                return
            row = send(client, payload(index))
            with lock:
                rows.append(row)

    with ThreadPoolExecutor(concurrency) as pool:
        for future in [pool.submit(worker) for _ in range(concurrency)]:
            future.result()
    return rows


def run_scenario(client: httpx.Client, concurrency: int, requests: int,
                 burst: bool = False) -> dict[str, Any]:
    before = edge_samples(client.get("/metrics").raise_for_status().text)
    started = time.perf_counter()
    rows = (run_burst if burst else run_closed)(client, concurrency, requests)
    elapsed = time.perf_counter() - started
    time.sleep(1.5)  # an LLM call dropped at the limit is still recorded a little later
    after = edge_samples(client.get("/metrics").raise_for_status().text)
    return {
        "concurrency": concurrency, "elapsed_s": round(elapsed, 1), **summarize(rows),
        **({"burst": burst_summary(rows, concurrency)} if burst else {}),
        "stages": stage_summary(before, after), "rows": rows,
        "metrics_before": before, "metrics_after": after,
    }


def environment(args: argparse.Namespace, server: dict[str, Any]) -> dict[str, Any]:
    chip = platform.processor()
    if platform.system() == "Darwin":
        chip = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"],
                              capture_output=True, text=True).stdout.strip()
    weaviate = None
    if args.weaviate_url:
        weaviate = httpx.get(f"{args.weaviate_url.rstrip('/')}/v1/meta").raise_for_status().json()
    return {
        "measured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "client_machine": f"{platform.system()} {platform.machine()}, {chip}",
        "llm": server["llm"], "intent_threshold": server["vdb"]["threshold"],
        "weaviate_version": weaviate and weaviate["version"],
        "note": args.note,
    }


def ollama_parallel(log: str) -> dict[str, Optional[int]]:
    """What an Ollama server log says about parallelism; the last start and model load count.

    `num_parallel` is the setting. `slots` is what the loaded model really got.
    """
    def last(pattern: str) -> Optional[int]:
        found = re.findall(pattern, log)
        return int(found[-1]) if found else None

    return {"num_parallel": last(r"OLLAMA_NUM_PARALLEL:(\d+)"), "slots": last(r"n_slots = (\d+)")}


def to_markdown(report: dict[str, Any]) -> str:
    def percent(value: Optional[float]) -> str:
        return "-" if value is None else f"{value * 100:.1f}%"

    lines = [
        "| concurrency | requests | latency_ms p50 / p95 / max | <= 1200 ms | degraded | errors "
        "| llm calls <= 1.2 s | embed / search mean ms |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for s in report["scenarios"]:
        stages = s["stages"]
        llm = stages.get("llm")
        means = " / ".join(str(stages[n]["mean_ms"]) if n in stages else "-"
                           for n in ("embed", "search"))
        lines.append(
            f"| {s['concurrency']} | {s['requests']} | {s['latency_ms_p50']} / "
            f"{s['latency_ms_p95']} / {s['latency_ms_max']} | {percent(s['within_budget'])} "
            f"| {percent(s['degraded'])} | {percent(s['errors'])} {s['errors_by_code'] or ''} "
            f"| {percent(llm['within_budget']) + ' of ' + str(llm['count']) if llm else '-'} "
            f"| {means} |"
        )
    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--concurrency", type=int, nargs="+", default=[2, 4, 8])
    parser.add_argument("--requests", type=int, default=48, help="per scenario")
    parser.add_argument("--burst", action="store_true",
                        help="the requests of a scenario arrive N at a time, all need the LLM")
    parser.add_argument("--warmup-limit", type=float, default=60, help="seconds")
    parser.add_argument("--weaviate-url", help="only to record its version")
    parser.add_argument("--note", default="", help="what is real and what is a stub")
    parser.add_argument("--ollama-log", type=Path,
                        help="server log, to record the OLLAMA_NUM_PARALLEL in effect")
    parser.add_argument("--out", type=Path, help="JSON with every request and /metrics snapshot")
    args = parser.parse_args(argv)
    if min(args.concurrency) < 1 or args.requests < 1:
        parser.error("--concurrency and --requests must be positive")

    key = next((k.strip() for k in os.getenv("EDGE_API_KEYS", "").split(",") if k.strip()), None)
    if not key:
        print("EDGE_API_KEYS is not set", file=sys.stderr)
        return 2
    with httpx.Client(
        base_url=args.url, headers={"Authorization": f"Bearer {key}"}, timeout=10,
        limits=httpx.Limits(max_connections=max(args.concurrency) + 1),
    ) as client:
        server = client.get("/config").raise_for_status().json()
        if server["llm"]["backend"] not in FREE_LLM_BACKENDS:
            print(f"Refusing: LLM_PROVIDER={server['llm']['backend']} is paid", file=sys.stderr)
            return 2
        report = {"environment": environment(args, server)}
        report["warmup"] = warm_up(client, args.warmup_limit)
        if args.ollama_log:  # after the warm-up, which loads the model
            report["environment"]["ollama"] = ollama_parallel(
                args.ollama_log.read_text("utf-8", errors="replace"))
        if not report["warmup"]["warm"]:
            print("WARNING: no answer from the LLM during the warm-up; see `warmup`",
                  file=sys.stderr)
        report["scenarios"] = [run_scenario(client, n, args.requests, args.burst)
                               for n in args.concurrency]
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print(json.dumps(report["environment"], ensure_ascii=False))
    print(f"warm-up: {len(report['warmup']['attempts'])} request(s), warm={report['warmup']['warm']}")
    print(to_markdown(report))
    for s in report["scenarios"]:
        if args.burst:
            print(s["concurrency"], json.dumps(s["burst"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
