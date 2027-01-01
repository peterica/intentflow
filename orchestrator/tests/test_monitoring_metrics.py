"""
Dashboards and alert rules may only use what GET /metrics exports.

The exported metrics are read from the real app in a fresh interpreter, because other
tests register the unused metrics of monitoring/metrics_collector.py in this process.
Offline: there is no PromQL parser here, only a check of names, labels and label values.
monitoring/prometheus/alerts_test.yml tests the thresholds with promtool.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from prometheus_client.parser import text_string_to_metric_families

ROOT = Path(__file__).resolve().parents[2]
MONITORING = ROOT / "monitoring"
DASHBOARDS = sorted((MONITORING / "grafana" / "dashboards").rglob("*.json"))
ALERTS = MONITORING / "prometheus" / "alerts" / "intentflow_alerts.yml"
GUIDE = ROOT / "docs" / "monitoring" / "METRICS_GUIDE.md"

# prometheus_client reads these from /proc, so they are missing on macOS.
PROCESS_METRICS = {
    "process_virtual_memory_bytes", "process_resident_memory_bytes",
    "process_start_time_seconds", "process_cpu_seconds_total",
    "process_open_fds", "process_max_fds",
}
# Recorded by Prometheus for every target, not exported by the app.
SCRAPE_METRICS = {"up"}
APP_METRICS = {
    "edge_query_requests_total", "edge_query_errors_total", "edge_query_duration_seconds",
    "edge_stage_duration_seconds", "edge_guardrail_blocked_total", "edge_degraded_total",
    "edge_llm_busy_total", "tool_executions_total",
    "edge_llm_circuit_open", "edge_llm_unreachable_total", "edge_llm_circuit_skipped_total",
}

# One event per metric whose series appear with their first event.
SCRIPT = """
from fastapi.testclient import TestClient
from orchestrator.app import app
from orchestrator.monitoring import edge_metrics
edge_metrics.count_answer("READ", "llm", False)
edge_metrics.count_tool("aircon_set", "applied")
with TestClient(app) as client:
    print("RESULT" + client.get("/metrics").text)
"""

FUNCTIONS = {
    "sum", "avg", "min", "max", "count", "topk", "rate", "increase", "histogram_quantile",
    "vector",
}
GROUPING = r"\b(?:by|without|on|ignoring|group_left|group_right)\s*\(([^)]*)\)"


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    """{sample name: {label: values}} of GET /metrics."""
    proc = subprocess.run(
        [sys.executable, "-c", SCRIPT], cwd=tmp_path_factory.mktemp("metrics"),
        env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    samples = {}
    for family in text_string_to_metric_families(proc.stdout.split("RESULT", 1)[1]):
        for sample in family.samples:
            labels = samples.setdefault(sample.name, {})
            for label, value in sample.labels.items():
                labels.setdefault(label, set()).add(value)
    for name in PROCESS_METRICS | SCRAPE_METRICS:
        samples.setdefault(name, {})
    return samples


def allowed_values(name, label, exported):
    """Values that a selector may name. Labels without a fixed start value are listed here."""
    if name == "edge_query_requests_total":
        return {
            "risk_grade": {"READ", "SAFE_ACTION", "CONFIRM_ACTION", "BLOCKED", "none"},
            "source": {"intent", "llm", "default", "guard", "error"},
            "degraded": {"true", "false"},
        }[label]
    return exported[name][label]


def problems(expr, exported):
    """What `expr` uses that GET /metrics does not export."""
    found = []
    # Labels that Prometheus adds to every series of the scrape job.
    target_labels = {"job": {"intentflow"}, "instance": None, "service": None, "component": None}
    selectors = []

    def take_selector(match):
        selectors.append((match[1], match[2]))
        return match[1]

    rest = re.sub(r"\b([a-zA-Z_:][\w:]*)\s*\{([^}]*)\}", take_selector, expr)
    rest = re.sub(r"\[[^\]]*\]", " ", rest)
    grouped = {
        label.strip() for labels in re.findall(GROUPING, rest)
        for label in labels.split(",") if label.strip()
    }
    rest = re.sub(GROUPING, " ", rest)
    names = set(re.findall(r"(?<![\w.])[a-zA-Z_:][\w:]*", rest)) - FUNCTIONS - {"and", "or", "unless"}

    unknown = names - exported.keys()
    found += [f"metric {name}" for name in sorted(unknown)]
    labels = {label for name in names - unknown for label in exported[name]}
    found += [f"grouping label {label}" for label in sorted(grouped - labels - target_labels.keys())]
    for name, matchers in selectors:
        if name in unknown:
            continue
        for label, operator, value in re.findall(r'(\w+)\s*(=~|!~|!=|=)\s*"([^"]*)"', matchers):
            if label in target_labels:
                values = target_labels[label]
            elif label in exported[name]:
                values = allowed_values(name, label, exported)
            else:
                found.append(f"label {name}.{label}")
                continue
            wanted = value.split("|") if "~" in operator else [value]
            found += [f"value {name}.{label}={v}" for v in wanted if values and v not in values]
    return found


def alert_rules():
    groups = yaml.safe_load(ALERTS.read_text("utf-8"))["groups"]
    return [rule for group in groups for rule in group["rules"]]


def base_name(sample):
    return re.sub(r"_(bucket|count|sum)$", "", sample)


def test_inventory_is_what_the_app_exports(exported):
    names = {base_name(n) for n in exported if not n.endswith("_created")} - SCRAPE_METRICS
    python_metrics = {n for n in names if n.startswith("python_")}
    assert names - python_metrics - PROCESS_METRICS == APP_METRICS


def test_guide_lists_every_exported_metric(exported):
    listed = set(re.findall(r"^\| `(\w+)`", GUIDE.read_text("utf-8").split("## Not exported")[0], re.M))
    assert listed == {
        base_name(n) for n in exported if not n.endswith("_created")
    } - SCRAPE_METRICS


@pytest.mark.parametrize("path", DASHBOARDS, ids=lambda path: path.stem)
def test_dashboard_queries_exported_metrics(path, exported):
    for panel in json.loads(path.read_text("utf-8"))["panels"]:
        for target in panel["targets"]:
            assert problems(target["expr"], exported) == [], panel["title"]


def test_alert_rules_query_exported_metrics(exported):
    for rule in alert_rules():
        assert problems(rule["expr"], exported) == [], rule["alert"]


@pytest.mark.parametrize("expr, expected", [
    ("rate(api_errors_total[5m]) > 0.05", ["metric api_errors_total"]),
    ("cpu_usage_percent > 80", ["metric cpu_usage_percent"]),
    ('rate(intent_matches_total{source="llm"}[5m])', ["metric intent_matches_total"]),
    ("sum by (endpoint) (rate(edge_degraded_total[5m]))", ["grouping label endpoint"]),
    ('edge_degraded_total{stage="llm"}', ["label edge_degraded_total.stage"]),
    ('edge_query_errors_total{code=~"INTERNAL|OOPS"}', ["value edge_query_errors_total.code=OOPS"]),
    # Not a bucket boundary, so the series does not exist.
    ('edge_stage_duration_seconds_bucket{stage="llm",le="1.3"}',
     ["value edge_stage_duration_seconds_bucket.le=1.3"]),
    ('sum by (source) (edge_query_requests_total{source!="error"})', []),
])
def test_unexported_use_is_found(expr, expected, exported):
    assert problems(expr, exported) == expected


def test_alert_rules_are_complete():
    for rule in alert_rules():
        assert rule["for"] and rule["labels"]["component"]
        assert rule["labels"]["severity"] in ("warning", "critical")
        assert rule["annotations"]["summary"] and rule["annotations"]["description"]


@pytest.mark.parametrize("name", ["alertmanager.yml", "alertmanager.telegram.yml"])
def test_critical_alert_mutes_the_warning_of_the_same_name(name):
    """inhibit_rules compare `alertname`, so both levels need the same one."""
    config = yaml.safe_load((MONITORING / "alertmanager" / name).read_text("utf-8"))
    (inhibit,) = config["inhibit_rules"]
    assert inhibit["source_match"] == {"severity": "critical"}
    assert inhibit["target_match"] == {"severity": "warning"}
    assert "alertname" in inhibit["equal"]
    severities = {}
    for rule in alert_rules():
        severities.setdefault(rule["alert"], []).append(rule["labels"]["severity"])
    pairs = {alert for alert, levels in severities.items() if len(levels) == 2}
    assert pairs == {"EdgeServerErrors", "EdgeDegradedAnswers"}
    assert all(len(set(levels)) == len(levels) for levels in severities.values())
