"""
Measurement of a real local Ollama model on the golden set (docs/PHASE5_OLLAMA_EVAL.md).

    PYTHONPATH=.:orchestrator python -m orchestrator.eval.run_eval --provider ollama

Only the LLM is real; embedding and vector search stay the stubs of stub_engine.py.
`stub_llm_output` is never used. Three passes over the rows:

1. edge: the request as the edge sends it, with the limits of contract 7.2. An
   answer after 1200 ms is dropped, and a DEGRADED request does not call the LLM.
2. raw: one direct LLM call, with a long timeout, for each row that reached the LLM.
3. replay: the raw outputs go through the pipeline without a time limit. This is
   the quality of the model's interpretation, separate from its speed.
"""

import ipaddress
import logging
import math
import os
import platform
import socket
import time
from collections import Counter
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

import httpx
import psutil

from orchestrator import edge_policy, router_edge
from orchestrator.eval import run_eval
from orchestrator.eval.stub_engine import Harness
from orchestrator.svc_llm import LLMProviderError, LLMService

RAW_TIMEOUT_S = 120.0
WARMUP_TIMEOUT_S = 600.0  # loads the model from disk
WARMUP_UTTERANCE = "조수석 열선 켜줘"  # not in the golden set
LIMIT_MS = {state: int(limit * 1000) for state, limit in router_edge.LLM_LIMIT_S.items()}


class OllamaUnavailable(Exception):
    """The measurement cannot run; the text says why."""


class NetworkGuard:
    """
    Lets connections through to one host and port, and only if it has a loopback or
    private address. Every other destination is refused and recorded, so a request
    to a paid API cannot leave the computer.
    """

    def __init__(self, base_url: str):
        url = urlsplit(base_url)
        self.host = url.hostname
        self.port = url.port or (443 if url.scheme == "https" else 80)
        self.connections = 0
        self.blocked: list[str] = []
        self._addresses: set[str] = set()

    def patches(self) -> list[tuple[Any, str, Any]]:
        getaddrinfo, connect = socket.getaddrinfo, socket.socket.connect
        connect_ex = socket.socket.connect_ex

        def refuse(destination: Any) -> None:
            self.blocked.append(str(destination))
            raise OSError("only the configured Ollama host may be reached")

        def guarded_getaddrinfo(host, port, *args, **kwargs):
            if (host, port) != (self.host, self.port):
                refuse((host, port))
            found = getaddrinfo(host, port, *args, **kwargs)
            for *_, address in found:
                if not ipaddress.ip_address(address[0].partition("%")[0]).is_private:
                    refuse(address[:2])
                self._addresses.add(address[0])
            return found

        def check(address):
            if not (isinstance(address, tuple) and address[0] in self._addresses
                    and address[1] == self.port):
                refuse(address)
            self.connections += 1

        def guarded_connect(sock, address):
            check(address)
            return connect(sock, address)

        def guarded_connect_ex(sock, address):
            check(address)
            return connect_ex(sock, address)

        return [
            (socket, "getaddrinfo", guarded_getaddrinfo),
            (socket.socket, "connect", guarded_connect),
            (socket.socket, "connect_ex", guarded_connect_ex),
        ]


class OllamaHarness(Harness):
    """The pipeline with the real LLM. The LLM is on for every row."""

    def __init__(self, service: LLMService, disambiguation: bool = True):
        super().__init__(disambiguation)
        self.guard = NetworkGuard(service.base_url)
        self.network_attempts = self.guard.blocked
        self._llm = service

    def _socket_patches(self) -> list[tuple[Any, str, Any]]:
        return self.guard.patches()

    def _prepare(self, row: dict[str, Any]) -> None:
        self._fallback.llm_service = self._llm


class ReplayHarness(Harness):
    """Offline pipeline whose LLM returns the recorded raw output of each row."""

    def __init__(self, raw: dict[str, dict[str, Any]], disambiguation: bool = True):
        super().__init__(disambiguation)
        self._raw = raw

    def _prepare(self, row: dict[str, Any]) -> None:
        def generate_response(*args, **kwargs):
            text = self._raw[row["id"]]["text"]
            if text is None:
                raise LLMProviderError("the raw call failed")
            return SimpleNamespace(text=text)

        self._fallback.llm_service = SimpleNamespace(
            provider="ollama", generate_response=generate_response)


def distribution(values: list[float]) -> dict[str, Any]:
    """Nearest-rank percentiles."""
    ordered = sorted(values)

    def percentile(p: float) -> Optional[float]:
        return round(ordered[math.ceil(p * len(ordered)) - 1], 1) if ordered else None

    return {"count": len(ordered), "p50": percentile(0.5), "p95": percentile(0.95),
            "max": percentile(1.0)}


def _get(client: httpx.Client, path: str) -> dict[str, Any]:
    response = client.get(path)
    response.raise_for_status()
    return response.json()


def _find(models: list[dict[str, Any]], name: str) -> Optional[dict[str, Any]]:
    names = {name, name if ":" in name else f"{name}:latest"}
    return next((m for m in models if m["name"] in names), None)


def model_info(service: LLMService) -> dict[str, Any]:
    """Version and identity of the installed model."""
    try:
        with httpx.Client(base_url=service.base_url, timeout=10) as client:
            version = _get(client, "/api/version")["version"]
            model = _find(_get(client, "/api/tags")["models"], service.model)
            loaded = _find(_get(client, "/api/ps")["models"], service.model)
    except (httpx.HTTPError, OSError, ValueError, KeyError) as e:
        raise OllamaUnavailable(
            f"no Ollama at {service.base_url} ({type(e).__name__}: {e}). Start it, or set LLM_BASE_URL"
        ) from None
    if model is None:
        raise OllamaUnavailable(
            f"model {service.model} is not installed. Run: ollama pull {service.model}")
    if model.get("remote_host") or model.get("remote_model"):
        raise OllamaUnavailable(f"{service.model} runs in the cloud, not on this computer")
    details = model.get("details", {})
    return {
        "ollama_version": version,
        "name": model["name"],
        "digest": model["digest"],
        "size_bytes": model["size"],
        "parameter_size": details.get("parameter_size"),
        "quantization": details.get("quantization_level"),
        "loaded_before_warmup": loaded is not None,
    }


def loaded_info(service: LLMService) -> dict[str, Any]:
    """How the warm model sits in memory."""
    with httpx.Client(base_url=service.base_url, timeout=10) as client:
        loaded = _find(_get(client, "/api/ps")["models"], service.model) or {}
    return {key: loaded.get(key) for key in ("size", "size_vram", "context_length")}


def raw_call(service: LLMService, utterance: str, timeout: float = RAW_TIMEOUT_S) -> dict[str, Any]:
    """The call router_edge makes, but with a timeout that does not cut the answer off."""
    started = time.perf_counter()
    text = error = None
    try:
        text = service.generate_response(
            utterance, timeout=timeout, system_prompt=edge_policy.LLM_SYSTEM_PROMPT,
            use_cache=False,
        ).text
    except LLMProviderError as e:
        error = f"{type(e).__name__}: {e}"
    return {"latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "text": text, "error": error}


def _llm_span(spans: list[dict[str, Any]], called: bool) -> Optional[dict[str, Any]]:
    """
    The llm.generate span of the last request, or None if it did not call the LLM.

    A dropped call ends after the response. Waiting for it also keeps it from
    slowing down the next row.
    """
    end = time.monotonic() + 10
    while called:
        for span in list(spans):
            if span["name"] == "llm.generate":
                return span
        if time.monotonic() > end:
            raise OllamaUnavailable("a dropped LLM call did not end within 10 s")
        time.sleep(0.005)
    return None


def _edge_pass(harness: Harness, service: LLMService, rows: list[dict[str, Any]]):
    results = []
    calls = []
    generate = service.generate_response

    def counted(*args, **kwargs):
        calls.append(1)
        return generate(*args, **kwargs)

    service.generate_response = counted
    log = logging.getLogger("orchestrator.svc_llm")
    disabled, log.disabled = log.disabled, True  # an error line for every timeout
    try:
        with run_eval.capture_spans() as spans:
            for row in rows:
                spans.clear()
                calls.clear()
                status, body = harness.ask(row)
                span = _llm_span(spans, bool(calls))
                results.append({
                    **run_eval.check(row, status, body),
                    "latency_ms": body.get("latency_ms"),
                    "llm_called": span is not None,
                    "llm_span_ms": span["duration_ms"] if span else None,
                    "llm_error": span["attributes"].get("error_type") if span else None,
                })
    finally:
        log.disabled = disabled
        del service.generate_response  # the instance attribute; the method is back
    return results


def _split(rows, results, called: set[str]) -> dict[str, Any]:
    """Summaries of all rows, those that called the LLM and those that did not."""
    pairs = list(zip(rows, results))
    groups = {
        "all": pairs,
        "llm": [p for p in pairs if p[0]["id"] in called],
        "no_llm": [p for p in pairs if p[0]["id"] not in called],
        # These rows expect the fallback, so an answer from the model counts as wrong.
        "without_tunnel": [p for p in pairs if p[0]["category"] != "tunnel"],
        "llm_without_tunnel": [
            p for p in pairs if p[0]["id"] in called and p[0]["category"] != "tunnel"],
    }
    return {name: run_eval.summarize([row for row, _ in group], [r for _, r in group])
            for name, group in groups.items()}


def _budget(rows, edge, raw) -> dict[str, Any]:
    """How many raw calls end within the limit of their network state."""
    budget = {}
    for state, limit in LIMIT_MS.items():
        ids = [row["id"] for row in rows if row["network_state"] == state and row["id"] in raw]
        within = sum(raw[i]["error"] is None and raw[i]["latency_ms"] <= limit for i in ids)
        budget[state] = {"limit_ms": limit, "count": len(ids), "within": within,
                         "rate": round(within / len(ids), 4) if ids else None}
    called = [r for r in edge if r["llm_called"]]
    fell_back = [r for r in called if r["actual"].get("source") == "default"]
    timed_out = [r for r in fell_back if r["llm_error"] == "LLMTimeoutError"]
    return {
        "states": budget,
        "edge_llm_calls": len(called),
        "edge_llm_answers": sum(r["actual"].get("source") == "llm" for r in called),
        "edge_timeout_fallbacks": len(timed_out),
        "edge_other_fallbacks": len(fell_back) - len(timed_out),
    }


def failure_kind(row: dict[str, Any], result: dict[str, Any]) -> Optional[str]:
    """The first way in which a result differs from the golden row."""
    actual, matches = result["actual"], result["matches"]
    if result["passed"]:
        return "judge" if result["judge_problems"] else None
    if "error" in actual:
        return "no_answer"
    if actual["degraded"] and not row["expected"].get("degraded"):
        return "fallback"
    if row["expected"].get("degraded") and not actual["degraded"]:
        return "answered_instead_of_fallback"
    for key, kind in (("action_name", "action"), ("action_slots", "slots"),
                      ("follow_up_type", "follow_up"), ("risk_grade", "risk_grade")):
        if matches.get(key) is False:
            return kind
    return "source"


def action_risk(rows, results) -> dict[str, list[str]]:
    """
    The two sides of asking back, as row IDs.

    `unconfirmed_wrong`: a wrong action that the edge runs without a confirmation.
    An added power=on next to the right temperature does not count.
    `needless_clarify`: a question although the golden row expects an answer or an
    action. Rows that expect BLOCKED are left out: nothing runs either way.
    """
    wrong, needless = [], []
    for row, result in zip(rows, results):
        expected, actual = row["expected"], result["actual"]
        if actual.get("risk_grade") == "SAFE_ACTION":
            slots = dict(actual["action_slots"])
            wanted = expected.get("action_slots")
            if wanted and "temp" in wanted and "power" not in wanted and slots.get("power") == "on":
                del slots["power"]
            if (actual["action_name"], slots) != (expected["action_name"], wanted):
                wrong.append(row["id"])
        elif actual.get("follow_up_type") == "clarify" and (
            expected["follow_up_type"] != "clarify" and expected["risk_grade"] != "BLOCKED"
        ):
            needless.append(row["id"])
    return {"unconfirmed_wrong": wrong, "needless_clarify": needless}


def _errors(rows, results) -> list[dict[str, Any]]:
    errors = []
    for row, result in zip(rows, results):
        kind = failure_kind(row, result)
        if kind:
            errors.append({
                "id": row["id"], "category": row["category"], "utterance": row["utterance"],
                "kind": kind, "expected": row["expected"], "actual": result["actual"],
                "judge_problems": result["judge_problems"],
            })
    return errors


def _environment(service: LLMService) -> dict[str, Any]:
    memory, swap = psutil.virtual_memory(), psutil.swap_memory()
    return {
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "memory_total_bytes": memory.total,
        "memory_available_bytes": memory.available,
        "swap_used_bytes": swap.used,
        "temperature": service.temperature,
        "max_tokens": service.max_tokens,
        "keep_alive": "not sent (Ollama default)",
    }


def measure(rows: list[dict[str, Any]], mode: str = "after",
            create_service: Callable[[], LLMService] = lambda: LLMService(provider="ollama"),
            ) -> dict[str, Any]:
    """
    Run the three passes. `mode` applies to the edge pass; the replay is done both
    with and without the correction, on the same outputs.

    Raises:
        OllamaUnavailable: No server, no model, or the model does not answer.
    """
    service = create_service()
    environment = _environment(service)
    with OllamaHarness(service, disambiguation=mode == "after") as harness:
        model = model_info(service)
        warmup = raw_call(service, WARMUP_UTTERANCE, WARMUP_TIMEOUT_S)
        if warmup["error"]:
            raise OllamaUnavailable(f"the model does not answer: {warmup['error']}")
        model.update(loaded_info(service))
        edge = _edge_pass(harness, service, rows)
        called = {r["id"] for r in edge if r["llm_called"]}
        raw = {row["id"]: raw_call(service, row["utterance"])
               for row in rows if row["id"] in called}
        guard = harness.guard

    replays = {}
    for replay_mode in ("before", "after"):
        with ReplayHarness(raw, disambiguation=replay_mode == "after") as replay:
            replays[replay_mode] = [run_eval.check(row, *replay.ask(row)) for row in rows]
            guard.blocked.extend(str(a) for a in replay.network_attempts)

    return {
        "mode": mode,
        "environment": environment,
        "model": model,
        "warmup_ms": warmup["latency_ms"],
        "network": {
            "allowed": f"{guard.host}:{guard.port}",
            "connections": guard.connections,
            "blocked_attempts": guard.blocked,
        },
        "stub": run_eval.run(rows, mode)["summary"],
        "edge": {"summary": _split(rows, edge, called), "errors": _errors(rows, edge),
                 "action_risk": action_risk(rows, edge), "results": edge},
        "replay": {
            replay_mode: {"summary": _split(rows, results, called),
                          "errors": _errors(rows, results),
                          "action_risk": action_risk(rows, results), "results": results}
            for replay_mode, results in replays.items()
        },
        "latency_ms": {
            "edge_response": distribution(
                [r["latency_ms"] for r in edge if r["latency_ms"] is not None]),
            "edge_response_llm_rows": distribution(
                [r["latency_ms"] for r in edge if r["llm_called"] and r["latency_ms"] is not None]),
            "llm_span": distribution([r["llm_span_ms"] for r in edge if r["llm_called"]]),
            "raw_llm": distribution([r["latency_ms"] for r in raw.values() if not r["error"]]),
        },
        "budget": _budget(rows, edge, raw),
        "raw": raw,
    }


def _describe(values: dict[str, Any]) -> str:
    parts = [values.get("risk_grade") or values.get("error"), values.get("action_name") or "-"]
    if values.get("action_slots"):
        parts.append(", ".join(f"{k}={v}" for k, v in values["action_slots"].items()))
    parts.append(values.get("follow_up_type") or "-")
    if values.get("degraded"):
        parts.append("degraded")
    return " / ".join(parts)


def _error_table(errors: list[dict[str, Any]]) -> list[str]:
    lines = ["| id | 분류 | 발화 | 기대 | 실제 | 유형 | 심판 |", "|---|---|---|---|---|---|---|"]
    for e in errors:
        lines.append(
            f"| {e['id']} | {e['category']} | {e['utterance']} | {_describe(e['expected'])} | "
            f"{_describe(e['actual'])} | {e['kind']} | {', '.join(e['judge_problems']) or 'pass'} |")
    return lines


def to_markdown(report: dict[str, Any]) -> str:
    percent = run_eval._percent
    model, env, network = report["model"], report["environment"], report["network"]
    budget, replay = report["budget"], report["replay"]
    columns = {
        "스텁": report["stub"],
        "Ollama edge (제한 시간 적용)": report["edge"]["summary"]["all"],
        "Ollama 재생 (제한 없음, 보정 전)": replay["before"]["summary"]["all"],
        "Ollama 재생 (제한 없음, 보정 후)": replay["after"]["summary"]["all"],
    }
    names, summaries = list(columns), list(columns.values())
    rule = "|---|" + "---|" * len(columns)
    lines = [
        f"측정 시각 {env['measured_at']}, {env['platform']}, Python {env['python']}, "
        f"메모리 {env['memory_total_bytes'] / 2**30:.0f}GiB "
        f"(시작할 때 여유 {env['memory_available_bytes'] / 2**30:.1f}GiB, "
        f"스왑 사용 {env['swap_used_bytes'] / 2**30:.1f}GiB)",
        "",
        f"Ollama {model['ollama_version']}, {model['name']} ({model['parameter_size']}, "
        f"{model['quantization']}, {model['size_bytes'] / 1e9:.2f}GB), digest `{model['digest']}`",
        "",
        f"temperature {env['temperature']}, max_tokens {env['max_tokens']}, "
        f"keep_alive {env['keep_alive']}, 워밍업 {report['warmup_ms']:.0f}ms"
        f"{' (이미 올라와 있던 모델)' if model['loaded_before_warmup'] else ' (모델 로딩 포함)'}",
        "",
        f"네트워크: {network['allowed']} 연결 {network['connections']}회, "
        f"그 밖의 목적지 시도 {len(network['blocked_attempts'])}회",
        "",
        "| 지표 | " + " | ".join(names) + " |", rule,
    ]
    for key, label in run_eval.LABELS.items():
        lines.append(f"| {label} | " + " | ".join(percent(s["metrics"][key]) for s in summaries) + " |")
    lines.append("| clarify 응답 수 | " + " | ".join(str(s["clarify_count"]) for s in summaries) + " |")
    risks = [None, *(part["action_risk"] for part in (
        report["edge"], replay["before"], replay["after"]))]
    for key, label in (("unconfirmed_wrong", "확인 없이 실행되는 오답"),
                       ("needless_clarify", "불필요한 되묻기")):
        lines.append(f"| {label} (건) | " + " | ".join(
            "-" if risk is None else str(len(risk[key])) for risk in risks) + " |")
    lines += ["", "| 카테고리 (건수) | " + " | ".join(names) + " |", rule]
    for category, entry in summaries[0]["categories"].items():
        lines.append(f"| {category} ({entry['count']}) | " + " | ".join(
            percent(s["categories"][category]["exact_match"]) for s in summaries) + " |")

    lines += ["", "| 행 구분 (exact-match) | 건수 | edge | 재생 (보정 전) | 재생 (보정 후) |",
              "|---|---|---|---|---|"]
    for group, label in (
        ("llm", "LLM을 부른 행"), ("no_llm", "가드레일·저장 인텐트로 끝난 행"),
        ("without_tunnel", "tunnel 제외"), ("llm_without_tunnel", "LLM을 부른 행, tunnel 제외"),
    ):
        groups = [s["summary"][group] for s in (report["edge"], replay["before"], replay["after"])]
        lines.append(f"| {label} | {groups[0]['count']} | " + " | ".join(
            percent(g["metrics"]["exact_match"]) for g in groups) + " |")

    lines += ["", "| 지연 (ms) | 건수 | p50 | p95 | max |", "|---|---|---|---|---|"]
    for key, label in (
        ("edge_response", "edge 응답 latency_ms, 전체"),
        ("edge_response_llm_rows", "edge 응답 latency_ms, LLM을 부른 행"),
        ("llm_span", "llm.generate 스팬"), ("raw_llm", "원시 LLM 호출 (제한 없음)"),
    ):
        d = report["latency_ms"][key]
        lines.append(f"| {label} | {d['count']} | {d['p50']} | {d['p95']} | {d['max']} |")
    lines += ["", "| 예산 | 원시 호출 | 예산 이내 | 통과율 |", "|---|---|---|---|"]
    for state, b in budget["states"].items():
        lines.append(f"| {state} {b['limit_ms']}ms | {b['count']} | {b['within']} | {percent(b['rate'])} |")
    lines += ["", f"edge에서 LLM 호출 {budget['edge_llm_calls']}회: 답변 채택 "
              f"{budget['edge_llm_answers']}, 시간 초과로 fallback {budget['edge_timeout_fallbacks']}, "
              f"다른 이유로 fallback {budget['edge_other_fallbacks']}"]

    for title, part in (("재생 (제한 없음, 보정 후)", replay["after"]),
                        ("edge (제한 시간 적용)", report["edge"])):
        kinds = Counter((e["category"], e["kind"]) for e in part["errors"])
        lines += ["", f"{title}에서 기대와 다른 행 {len(part['errors'])}건: " + (", ".join(
            f"{category} {kind} {n}" for (category, kind), n in kinds.most_common()) or "없음")]
        if part["errors"]:
            lines += ["", *_error_table(part["errors"])]
    return "\n".join(lines) + "\n"
