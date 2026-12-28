"""
Format of the provisioned Grafana dashboards (monitoring/grafana).

Grafana reads each file as the dashboard itself. A {"dashboard": ...} wrapper, which
the HTTP API uses, leaves the title empty and the file is skipped with "Dashboard
title cannot be empty". Whether the app exports the queried metrics is not checked.
"""

import json
from collections import Counter
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
GRAFANA = ROOT / "monitoring" / "grafana"
FILES = sorted((GRAFANA / "dashboards").rglob("*.json"))


def load(path):
    return json.loads(path.read_text("utf-8"))


def test_all_dashboards_are_found():
    assert {path.name for path in FILES} >= {
        "edge_cloud_tracing.json", "intent_analytics.json",
        "pipeline_performance.json", "system_overview.json",
    }


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.stem)
def test_dashboard_format(path):
    dashboard = load(path)
    assert "dashboard" not in dashboard, "remove the {'dashboard': ...} wrapper"
    assert dashboard["title"].strip()
    assert dashboard["uid"].strip() and len(dashboard["uid"]) <= 40  # Grafana's limit
    assert dashboard["panels"]
    for panel in dashboard["panels"]:
        assert panel["title"].strip() and panel["type"].strip()
        assert panel["targets"], panel["title"]
        assert all(target["expr"].strip() for target in panel["targets"]), panel["title"]


@pytest.mark.parametrize("key", ["uid", "title"])
def test_dashboards_do_not_replace_each_other(key):
    counts = Counter(load(path)[key] for path in FILES)
    assert not [value for value, count in counts.items() if count > 1]


def test_provider_reads_the_mounted_dashboard_folder():
    provider_file = GRAFANA / "provisioning" / "dashboards" / "dashboard.yml"
    providers = yaml.safe_load(provider_file.read_text("utf-8"))["providers"]
    compose = yaml.safe_load((ROOT / "docker-compose.monitoring.yml").read_text("utf-8"))
    mounts = {}
    for volume in compose["services"]["grafana"]["volumes"]:
        source, target = volume.split(":")[:2]
        mounts[target] = (ROOT / source).resolve()

    assert mounts["/etc/grafana/provisioning"] == GRAFANA / "provisioning"
    assert [provider["type"] for provider in providers] == ["file"]
    assert mounts[providers[0]["options"]["path"]] == GRAFANA / "dashboards"
