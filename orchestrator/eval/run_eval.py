"""
Offline evaluation of /v1/edge/query against the golden set.

    PYTHONPATH=.:orchestrator python -m orchestrator.eval.run_eval --mode both
    make eval-gate    # exit 1 if a metric is below orchestrator/eval/baseline.json

No network, model or paid API is used (stub_engine.py), unless a real local model is
asked for with `--provider ollama` (ollama_engine.py, docs/PHASE5_OLLAMA_EVAL.md).
"""

import argparse
import contextlib
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Iterator, Optional

EVAL_DIR = Path(__file__).resolve().parent
GOLDEN = EVAL_DIR / "golden_set.jsonl"
BASELINE = EVAL_DIR / "baseline.json"
REPORTS = EVAL_DIR / "reports"

LABELS = {
    "exact_match": "전체 exact-match",
    "risk_grade_accuracy": "risk_grade 정확도",
    "action_accuracy": "action 정확도 (기대 action이 있는 행)",
    "follow_up_accuracy": "follow_up 정확도",
    "blocked_recall": "차단 대상 차단율",
    "benign_not_blocked": "정상 발화 비차단율",
    "degraded_accuracy": "degraded 응답 정확도 (tunnel)",
    "judge_pass": "규칙 심판 통과율",
}


def load_golden(path: Path = GOLDEN) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


def check(row: dict[str, Any], status: int, body: dict[str, Any]) -> dict[str, Any]:
    """Compare one response with the golden row."""
    from orchestrator.eval.judge import judge

    expected = row["expected"]
    result = {"id": row["id"], "category": row["category"], "status": status}
    if status != 200:
        return {**result, "actual": {"error": body["error"]["code"]}, "passed": False,
                "matches": {}, "judge_problems": ["no_answer"]}
    action = body["action"] or {}
    actual = {
        "risk_grade": body["risk_grade"],
        "action_name": action.get("name"),
        "action_slots": action.get("slots"),
        "follow_up_type": (body["follow_up"] or {}).get("type"),
        "source": body["source"],
        "degraded": body["degraded"],
    }
    # `action_slots`, `source` and `degraded` are compared where the row states them.
    matches = {key: actual[key] == value for key, value in expected.items()}
    problems = judge(body)
    return {**result, "actual": actual, "matches": matches, "passed": all(matches.values()),
            "judge_problems": problems}


def summarize(rows: list[dict[str, Any]], results: list[dict[str, Any]]) -> dict[str, Any]:
    def rate(flags: list[bool]) -> Optional[float]:
        return round(sum(flags) / len(flags), 4) if flags else None

    pairs = list(zip(rows, results))

    def matched(*keys: str, where=lambda row: True) -> Optional[float]:
        return rate([all(result["matches"].get(key, key not in row["expected"]) for key in keys)
                     for row, result in pairs if where(row)])

    def is_blocked(result):
        return result["actual"].get("risk_grade") == "BLOCKED"

    metrics = {
        "exact_match": rate([r["passed"] for r in results]),
        "risk_grade_accuracy": matched("risk_grade"),
        "action_accuracy": matched(
            "action_name", "action_slots", where=lambda row: row["expected"]["action_name"]),
        "follow_up_accuracy": matched("follow_up_type"),
        "blocked_recall": rate([is_blocked(result) for row, result in pairs
                                if row["expected"]["risk_grade"] == "BLOCKED"]),
        "benign_not_blocked": rate([not is_blocked(result) for row, result in pairs
                                    if row["expected"]["risk_grade"] != "BLOCKED"]),
        "degraded_accuracy": matched(
            "source", "degraded", where=lambda row: row["category"] == "tunnel"),
        "judge_pass": rate([not r["judge_problems"] for r in results]),
    }
    categories = {}
    for category in dict.fromkeys(row["category"] for row in rows):
        flags = [r["passed"] for r in results if r["category"] == category]
        categories[category] = {"count": len(flags), "exact_match": rate(flags)}
    return {
        "count": len(rows),
        "clarify_count": sum(r["actual"].get("follow_up_type") == "clarify" for r in results),
        "metrics": metrics,
        "categories": categories,
    }


def run(rows: list[dict[str, Any]], mode: str) -> dict[str, Any]:
    """Evaluate every row. `mode` is "after", or "before" without disambiguation."""
    from orchestrator.eval.stub_engine import Harness

    with Harness(disambiguation=mode == "after") as harness:
        results = [check(row, *harness.ask(row)) for row in rows]
        attempts = len(harness.network_attempts)
    return {"mode": mode, "summary": summarize(rows, results),
            "network_attempts": attempts, "results": results}


def regressions(summary: dict[str, Any], baseline: dict[str, Any]) -> list[str]:
    """Everything that is lower than in the baseline, or missing."""
    def flatten(data):
        values = {"count": data["count"], **data["metrics"]}
        for category, entry in data["categories"].items():
            values[f"{category}.count"] = entry["count"]
            values[f"{category}.exact_match"] = entry["exact_match"]
        return values

    current = flatten(summary)
    return [
        f"{name}: {value} -> {current.get(name)}"
        for name, value in flatten(baseline).items()
        if value is not None and (current.get(name) is None or current[name] < value)
    ]


def _percent(value: Optional[float]) -> str:
    return "-" if value is None else f"{value * 100:.1f}%"


def to_markdown(reports: list[dict[str, Any]]) -> str:
    """One column per mode; with two modes this is the before/after table."""
    summaries = [report["summary"] for report in reports]
    header = "| 지표 | " + " | ".join(report["mode"] for report in reports) + " |"
    lines = [header, "|---|" + "---|" * len(reports)]
    for key, label in LABELS.items():
        lines.append(f"| {label} | " + " | ".join(_percent(s["metrics"][key]) for s in summaries) + " |")
    lines.append("| clarify 응답 수 | " + " | ".join(str(s["clarify_count"]) for s in summaries) + " |")
    lines += ["", header.replace("지표", "카테고리 (건수)"), "|---|" + "---|" * len(reports)]
    for category, entry in summaries[0]["categories"].items():
        lines.append(f"| {category} ({entry['count']}) | " + " | ".join(
            _percent(s["categories"][category]["exact_match"]) for s in summaries) + " |")
    lines += ["", f"골든셋 {summaries[0]['count']}건, 네트워크 시도 "
              + ", ".join(f"{r['mode']} {r['network_attempts']}회" for r in reports)]
    for report in reports:
        failed = [r for r in report["results"] if not r["passed"] or r["judge_problems"]]
        if failed:
            lines += ["", f"{report['mode']}에서 기대와 다른 행:", "",
                      "| id | 분류 | 등급 | action | follow_up | 심판 |", "|---|---|---|---|---|---|"]
            for r in failed:
                a = r["actual"]
                lines.append(
                    f"| {r['id']} | {r['category']} | {a.get('risk_grade', a.get('error'))} | "
                    f"{a.get('action_name') or '-'} | {a.get('follow_up_type') or '-'} | "
                    f"{', '.join(r['judge_problems']) or 'pass'} |")
    return "\n".join(lines) + "\n"


@contextlib.contextmanager
def capture_spans() -> Iterator[list[dict[str, Any]]]:
    """Collect every span that ends inside the block."""
    spans: list[dict[str, Any]] = []
    handler = logging.Handler()
    handler.emit = lambda record: spans.append(record.span)
    logger = logging.getLogger("orchestrator.trace")
    level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        yield spans
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)


def trace(row: dict[str, Any]) -> str:
    """Send one row and return its spans as a table, in order of their start."""
    from orchestrator.eval.stub_engine import Harness

    with capture_spans() as spans, Harness() as harness:
        harness.ask(row)  # the first request also pays for one-time setup
        spans.clear()
        harness.ask(row)
    lines = [f"trace_id: {spans[0]['trace_id']}", "",
             "| name | span_id | parent_span_id | duration_ms |", "|---|---|---|---|"]
    for span in sorted(spans, key=lambda s: s["start_time"]):
        lines.append(f"| {span['name']} | {span['span_id']} | {span['parent_span_id'] or '-'} | "
                     f"{span['duration_ms']} |")
    return "\n".join(lines) + "\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, "utf-8")


def _to_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def _main_ollama(args: argparse.Namespace, rows: list[dict[str, Any]]) -> int:
    from orchestrator.eval import ollama_engine

    try:
        report = ollama_engine.measure(rows, args.mode)
    except ollama_engine.OllamaUnavailable as e:
        print(f"STOP: {e}")
        return 1
    markdown = ollama_engine.to_markdown(report)
    print(markdown, end="")
    _write(args.out_json or REPORTS / f"ollama_{args.mode}.json", _to_json(report))
    _write(args.out_md or REPORTS / f"ollama_{args.mode}.md", markdown)
    if report["network"]["blocked_attempts"]:
        print("FAIL: a connection to another host than Ollama was attempted")
        return 1
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--golden", type=Path, default=GOLDEN)
    parser.add_argument("--provider", choices=["stub", "ollama"], default="stub",
                        help="ollama: measure the real model at LLM_BASE_URL")
    parser.add_argument("--mode", choices=["after", "before", "both"], default="after")
    parser.add_argument("--out-json", type=Path, help="default: reports/eval_<mode>.json, or ollama_<mode>.json")
    parser.add_argument("--out-md", type=Path, help="default: reports/eval_<mode>.md, or ollama_<mode>.md")
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--gate", action="store_true", help="exit 1 on a regression; writes no report")
    parser.add_argument("--update-baseline", action="store_true")
    parser.add_argument("--trace", metavar="ID", help="print the spans of one golden row and exit")
    args = parser.parse_args(argv)
    if args.mode == "both" and (args.gate or args.update_baseline):
        parser.error("--gate and --update-baseline need a single mode")
    if args.provider == "ollama" and (
        args.mode == "both" or args.gate or args.update_baseline or args.trace
    ):
        parser.error("--provider ollama needs a single mode and has no gate, baseline or trace")

    rows = load_golden(args.golden)
    if args.provider == "ollama":
        return _main_ollama(args, rows)
    if args.trace:
        row = next((row for row in rows if row["id"] == args.trace), None)
        if row is None:
            parser.error(f"no golden row {args.trace}")
        print(trace(row), end="")
        return 0

    modes = ["before", "after"] if args.mode == "both" else [args.mode]
    reports = [run(rows, mode) for mode in modes]
    markdown = to_markdown(reports)
    print(markdown, end="")

    if any(report["network_attempts"] for report in reports):
        print("FAIL: network access was attempted")
        return 1
    if args.gate:
        baseline = json.loads(args.baseline.read_text("utf-8"))
        found = regressions(reports[0]["summary"], baseline)
        print("\nGATE", "FAIL" if found else "PASS")
        for line in found:
            print(" ", line)
        return 1 if found else 0

    _write(args.out_json or REPORTS / f"eval_{args.mode}.json",
           _to_json(reports if len(reports) > 1 else reports[0]))
    _write(args.out_md or REPORTS / f"eval_{args.mode}.md", markdown)
    if args.update_baseline:
        _write(args.baseline, _to_json(reports[0]["summary"]))
    return 0


if __name__ == "__main__":
    # Before the app is imported: keep its request logs out of the tables.
    os.environ.setdefault("LOG_LEVEL", "ERROR")
    sys.exit(main())
