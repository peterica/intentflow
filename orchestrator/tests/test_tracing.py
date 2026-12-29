"""
Spans of /v1/edge/query and /v1/tools/execute, GET /metrics and the monitoring
files (docs/PHASE3_EVAL_REPORT.md).

The services are the offline stubs of orchestrator/eval.
"""

import asyncio
import contextvars
import json
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from orchestrator import router_edge, router_tools
from orchestrator.eval.stub_engine import API_KEY, Harness, stable_uuid4
from orchestrator.log_system import (
    clear_context, get_current_span, get_span_id, get_trace_id, init_request, start_span
)
from orchestrator.log_system.structured_logger import StructuredFormatter
from orchestrator.monitoring import edge_metrics

ROOT = Path(__file__).resolve().parents[2]
MONITORING = ROOT / "monitoring"
CHILDREN = ["guardrail.input", "retrieval.embed", "retrieval.search", "llm.generate",
            "policy.decide", "response.validate"]


@pytest.fixture
def spans(caplog):
    caplog.set_level(logging.DEBUG)
    return lambda: [r.span for r in caplog.records if r.name == "orchestrator.trace"]


@pytest.fixture
def harness():
    router_tools.sessions.clear()
    router_tools.idempotency.clear()
    with Harness() as active:
        yield active
        assert active.network_attempts == []


def row(utterance="비밀발화 틀어줘", output=None, row_id="trace", **changes):
    return {
        "id": row_id, "utterance": utterance, "escalation_reason": "unknown",
        "edge_intent": "unknown", "edge_confidence": 0.3, "network_state": "ONLINE",
        "deadline_ms": 2000, "risk_hint": None,
        "stub_llm_output": output or {
            "reply_text": "비밀답변", "actions": [{"name": "radio_tune", "slots": {"station": "비밀방송"}}]
        }, **changes,
    }


def execute(harness, name="aircon_set", slots=None, key="idem-key-0001", token=API_KEY):
    return harness._client.post(
        "/v1/tools/execute",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": key},
        json={"schema_version": "1.0", "request_id": stable_uuid4("r"), "session_id": "s_trace_0001",
              "action": {"name": name, "slots": {"temp": 24} if slots is None else slots}},
    )


def root_of(records):
    (root,) = [s for s in records if s["parent_span_id"] is None]
    return root


# --- Span API ------------------------------------------------------------------

def test_nested_spans(spans):
    trace_id, _ = init_request()
    assert (get_current_span(), get_span_id()) == (None, None)
    with start_span("outer", {"a": 1}) as outer:
        assert (get_current_span(), get_span_id()) == (outer, outer.span_id)
        with start_span("inner") as inner:
            inner.set_attributes(b=2)
        assert get_current_span() is outer
        with start_span("second"):
            pass
    assert get_current_span() is None
    inner_log, second_log, outer_log = spans()
    assert outer_log["parent_span_id"] is None
    assert inner_log["parent_span_id"] == second_log["parent_span_id"] == outer_log["span_id"]
    assert (outer_log["attributes"], inner_log["attributes"]) == ({"a": 1}, {"b": 2})
    for span in spans():
        assert span["event"] == "span"
        assert (span["trace_id"], span["otel_trace_id"]) == (trace_id, trace_id.replace("-", ""))
        assert re.fullmatch(r"[0-9a-f]{32}", span["otel_trace_id"])
        assert re.fullmatch(r"[0-9a-f]{16}", span["span_id"])
        assert span["duration_ms"] >= 0
        start, end = (datetime.fromisoformat(span[k]) for k in ("start_time", "end_time"))
        assert start.utcoffset().total_seconds() == 0 and start <= end
    clear_context()


def test_failed_span_logs_the_type_but_not_the_message(spans, caplog):
    with pytest.raises(ValueError):
        with start_span("failing"):
            raise ValueError("비밀발화")
    assert spans()[0]["attributes"] == {"error_type": "ValueError"}
    assert get_current_span() is None
    assert "비밀발화" not in str([r.__dict__ for r in caplog.records])


def test_clear_context_resets_the_current_span():
    with start_span("open"):
        clear_context()
        assert get_current_span() is None and get_trace_id() is None
    assert get_current_span() is None


def test_formatted_span_is_one_flat_json_line(caplog):
    caplog.set_level(logging.INFO)
    with start_span("step", {"count": 1}):
        pass
    line = StructuredFormatter().format(caplog.records[-1])
    data = json.loads(line)
    assert "\n" not in line and "span" not in data
    assert {"timestamp", "level", "logger", "event", "trace_id", "otel_trace_id", "span_id",
            "parent_span_id", "name", "start_time", "end_time", "duration_ms",
            "attributes"} <= set(data)
    assert (data["logger"], data["event"], data["name"]) == ("orchestrator.trace", "span", "step")


def test_concurrent_requests_do_not_share_spans(spans):
    barrier = threading.Barrier(6)

    def request(n):
        trace_id, _ = init_request()
        with start_span("root", {"n": n}):
            barrier.wait()
            with start_span("child", {"n": n}):
                barrier.wait()
        clear_context()
        return trace_id

    with ThreadPoolExecutor(max_workers=6) as pool:
        trace_ids = list(pool.map(request, range(6)))
    roots = {s["attributes"]["n"]: s for s in spans() if s["name"] == "root"}
    children = [s for s in spans() if s["name"] == "child"]
    assert len(roots) == len(children) == 6
    for child in children:
        root = roots[child["attributes"]["n"]]
        assert child["parent_span_id"] == root["span_id"]
        assert child["trace_id"] == root["trace_id"] == trace_ids[child["attributes"]["n"]]


# --- /v1/edge/query --------------------------------------------------------------

def test_edge_query_span_tree(harness, spans):
    status, body = harness.ask(row())
    assert (status, body["risk_grade"]) == (200, "SAFE_ACTION")
    records = spans()
    root = root_of(records)
    children = sorted((s for s in records if s is not root), key=lambda s: s["start_time"])
    assert (root["name"], [s["name"] for s in children]) == ("edge.query", CHILDREN)
    assert {s["parent_span_id"] for s in children} == {root["span_id"]}
    assert {s["trace_id"] for s in records} == {body["trace_id"]} == {stable_uuid4("trace trace")}
    assert len({s["span_id"] for s in records}) == len(records)
    assert all(0 <= s["duration_ms"] <= root["duration_ms"] for s in children)
    assert root["attributes"] == {
        "session_id": "s_eval_golden", "escalation_reason": "unknown", "network_state": "ONLINE",
        "risk_grade": "SAFE_ACTION", "source": "llm", "degraded": False,
        "latency_ms": body["latency_ms"],
    }


def test_blocked_query_has_only_the_steps_that_ran(harness, spans):
    harness.ask(row("시동 꺼"))
    assert [s["name"] for s in spans()] == ["guardrail.input", "response.validate", "edge.query"]
    assert spans()[0]["attributes"] == {"reason_code": "blocked_pattern"}


def test_corrected_proposal_is_visible_in_the_decide_span(harness, spans):
    harness.ask(row("음악 틀어", {"reply_text": "", "actions": [
        {"name": "nav_destination", "slots": {"dest": "음악"}}]}))
    (decide,) = [s for s in spans() if s["name"] == "policy.decide"]
    assert decide["attributes"]["disambiguation"] == "corrected"


def test_error_is_recorded_on_the_root(harness, spans):
    response = harness._client.post("/v1/edge/query", json={})
    assert response.status_code == 401
    assert root_of(spans())["attributes"] == {"error_code": "UNAUTHORIZED"}
    assert root_of(spans())["trace_id"] == response.headers["X-Trace-Id"]


def test_failed_llm_span_and_degraded_root(harness, spans):
    _, body = harness.ask(row(output={"error": "timeout"}))
    assert body["degraded"] is True
    by_name = {s["name"]: s for s in spans()}
    assert by_name["llm.generate"]["attributes"]["error_type"] == "LLMTimeoutError"
    assert by_name["edge.query"]["attributes"]["degraded"] is True


def test_abandoned_call_still_logs_its_span_in_the_same_trace(spans):
    """A worker that outlives its timeout: the span comes late but fits in the tree."""
    release = threading.Event()

    def slow():
        with router_edge._stage("llm"):
            release.wait(5)

    async def request():
        with start_span("edge.query"):
            with pytest.raises(asyncio.TimeoutError):
                await router_edge._call(slow, 0.05)

    trace_id, _ = init_request()
    contextvars.copy_context().run(asyncio.run, request())
    clear_context()
    assert [s["name"] for s in spans()] == ["edge.query"]
    release.set()
    for _ in range(200):
        if len(spans()) == 2:
            break
        threading.Event().wait(0.01)
    root, late = spans()
    assert (late["name"], late["parent_span_id"]) == ("llm.generate", root["span_id"])
    assert late["trace_id"] == root["trace_id"] == trace_id


# --- /v1/tools/execute -----------------------------------------------------------

def test_tool_spans(harness, spans):
    responses = [
        execute(harness), execute(harness), execute(harness, slots={"temp": 25}),
        execute(harness, "비밀도구"), execute(harness, "nav_destination", {"dest": "비밀역"}),
        execute(harness, "vehicle_status", {}), execute(harness, token="wrong"),
    ]
    assert [s["name"] for s in spans()] == ["tool.execute"] * 7
    assert [s["trace_id"] for s in spans()] == [r.headers["X-Trace-Id"] for r in responses]
    keys = ("tool_name", "risk_grade", "outcome", "replayed")
    assert [tuple(s["attributes"].get(k) for k in keys) for s in spans()] == [
        ("aircon_set", "SAFE_ACTION", "applied", False),
        ("aircon_set", "SAFE_ACTION", "replayed", True),
        ("aircon_set", "SAFE_ACTION", "rejected", False),
        (None, "BLOCKED", "blocked", False),
        ("nav_destination", "CONFIRM_ACTION", "rejected", False),
        ("vehicle_status", "READ", "read", False),
        (None, None, "rejected", False),
    ]


# --- Privacy -----------------------------------------------------------------

def test_spans_and_metrics_hold_no_personal_data(harness, spans, caplog):
    harness.ask(row())
    harness.ask(row(output={"reply_text": "비밀답변", "actions": []}))
    harness.ask(row(output={"error": "provider"}))
    execute(harness, "비밀도구", {"비밀슬롯": "비밀역"})
    execute(harness, "radio_tune", {"station": "비밀방송"}, key="secret-idem-key")
    assert len(spans()) > 10
    formatter = StructuredFormatter()
    logged = " ".join(
        str(r.__dict__) + json.dumps(json.loads(formatter.format(r)), ensure_ascii=False)
        for r in caplog.records
    ) + harness._client.get("/metrics").text
    for secret in ("비밀", "secret-idem-key", API_KEY):
        assert secret not in logged


# --- GET /metrics --------------------------------------------------------------

def samples(harness):
    response = harness._client.get("/metrics")
    assert response.status_code == 200
    assert response.headers["Content-Type"].startswith("text/plain; version=")
    return dict(
        line.rsplit(" ", 1) for line in response.text.splitlines() if not line.startswith("#")
    ), response.text


def test_metrics_count_requests(harness):
    before, _ = samples(harness)
    harness.ask(row())
    harness.ask(row(output={"error": "timeout"}))
    harness.ask(row("시동 꺼"))
    harness._client.post("/v1/edge/query", json={})
    execute(harness)
    execute(harness, "door_open", {})
    after, text = samples(harness)

    def increase(name):
        return float(after[name]) - float(before.get(name, 0))

    requests = "edge_query_requests_total"
    assert increase(requests + '{degraded="false",risk_grade="SAFE_ACTION",source="llm"}') == 1
    assert increase(requests + '{degraded="true",risk_grade="READ",source="default"}') == 1
    assert increase(requests + '{degraded="false",risk_grade="BLOCKED",source="guard"}') == 1
    assert increase(requests + '{degraded="false",risk_grade="none",source="error"}') == 1
    assert increase('edge_query_errors_total{code="UNAUTHORIZED"}') == 1
    assert increase('edge_query_errors_total{code="INTERNAL"}') == 0
    assert increase("edge_query_duration_seconds_count") == 3  # not the 401
    assert increase("edge_degraded_total") == 1
    assert increase('edge_guardrail_blocked_total{reason="blocked_pattern"}') == 1
    assert increase('edge_guardrail_blocked_total{reason="unknown_tool"}') == 1
    assert increase('tool_executions_total{outcome="applied",tool="aircon_set"}') == 1
    assert increase('tool_executions_total{outcome="blocked",tool="unknown"}') == 1
    stages = {s: increase(f'edge_stage_duration_seconds_count{{stage="{s}"}}')
              for s in edge_metrics.STAGES}
    assert stages == {"guard": 3, "embed": 2, "search": 2, "llm": 2, "decide": 1, "validate": 3}
    assert "door_open" not in text


def test_metrics_need_no_token_and_other_routes_still_work(harness):
    assert harness._client.get("/metrics").status_code == 200
    assert harness._client.get("/health").status_code == 200
    assert harness._client.get("/config").status_code == 200


# --- Monitoring files ------------------------------------------------------------

def test_prometheus_scrapes_the_api_port():
    config = yaml.safe_load((MONITORING / "prometheus" / "prometheus.yml").read_text("utf-8"))
    (job,) = [j for j in config["scrape_configs"] if j["job_name"] == "intentflow"]
    assert job["static_configs"][0]["targets"] == ["host.docker.internal:8000"]
    assert job.get("metrics_path", "/metrics") == "/metrics"


def test_dashboard_is_provisionable_and_uses_existing_metrics(harness):
    path = MONITORING / "grafana" / "dashboards" / "edge_cloud_tracing.json"
    dashboard = json.loads(path.read_text("utf-8"))
    # Grafana reads the file as the dashboard itself: a {"dashboard": ...} wrapper
    # fails with "Dashboard title cannot be empty".
    assert dashboard["title"] and dashboard["uid"] and len(dashboard["panels"]) == 7
    _, text = samples(harness)
    exported = {re.sub(r"_total$", "", n) for n in re.findall(r"^# TYPE (\S+)", text, re.M)}
    used = set()
    for panel in dashboard["panels"]:
        for target in panel["targets"]:
            used |= set(re.findall(r"\b((?:edge|tool)_\w+?)(?:_total|_bucket)\b", target["expr"]))
    assert used == {"edge_query_requests", "edge_query_duration_seconds",
                    "edge_stage_duration_seconds", "edge_guardrail_blocked", "edge_degraded",
                    "tool_executions"}
    assert used <= exported
