"""
monitoring/alertmanager/start.sh: which config Alertmanager starts with.

Runs the real script with a fake Alertmanager that prints its arguments. The tokens,
chat IDs and URLs are made up and nothing is sent.
"""

import os
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFIGS = ROOT / "monitoring" / "alertmanager"
TOKEN = "123456:dummy-token"
CHAT_ID = "-1001234567890"
WEBHOOK = "https://hooks.slack.example/services/dummy"
VARIABLES = ("ALERT_TELEGRAM_BOT_TOKEN", "ALERT_TELEGRAM_CHAT_ID", "ALERT_WEBHOOK_URL")


@pytest.fixture
def start(tmp_path):
    binary = tmp_path / "alertmanager"
    binary.write_text('#!/bin/sh\necho "$@"\nenv\n')
    binary.chmod(0o755)
    secrets = tmp_path / "secrets"
    secrets.mkdir()

    def run(token="", chat_id="", webhook=""):
        proc = subprocess.run(
            ["/bin/sh", str(CONFIGS / "start.sh")], capture_output=True, text=True, timeout=10,
            env={
                "PATH": os.environ["PATH"], **dict(zip(VARIABLES, (token, chat_id, webhook))),
                "ALERTMANAGER_CONFIG_DIR": str(CONFIGS), "ALERTMANAGER_SECRET_DIR": str(secrets),
                "ALERTMANAGER_BIN": str(binary),
            },
        )
        assert proc.returncode == 0, proc.stderr
        # Neither the log nor the arguments nor the environment of Alertmanager has a secret.
        for secret in (TOKEN, CHAT_ID, WEBHOOK):
            assert secret not in proc.stdout + proc.stderr
        config = Path(proc.stdout.split("--config.file=")[1].split()[0])
        files = {path.name: path for path in secrets.iterdir()}
        assert all(stat.S_IMODE(path.stat().st_mode) == 0o600 for path in files.values())
        return config, files, proc.stderr

    return run


def test_nothing_set_sends_no_notifications(start):
    config, files, log = start()
    assert config == CONFIGS / "alertmanager.no-webhook.yml"
    assert files == {} and "Telegram is off" not in log


def test_webhook_only_uses_slack(start):
    config, files, log = start(webhook=WEBHOOK)
    assert config == CONFIGS / "alertmanager.yml"
    assert files["slack_api_url"].read_text() == WEBHOOK
    assert "Telegram is off" not in log


@pytest.mark.parametrize("webhook", ["", WEBHOOK])
@pytest.mark.parametrize("chat_id", [CHAT_ID, "987654321"])
def test_telegram_is_rendered_and_wins_over_slack(start, chat_id, webhook):
    config, files, _ = start(TOKEN, chat_id, webhook)
    assert config == files["alertmanager.yml"]
    assert files["telegram_bot_token"].read_text() == TOKEN
    assert "slack_api_url" not in files
    text = config.read_text("utf-8")
    assert TOKEN not in text and "__ALERT_" not in text
    rendered = yaml.safe_load(text)
    (receiver,) = rendered["receivers"]
    assert rendered["route"]["receiver"] == receiver["name"]
    (telegram,) = receiver["telegram_configs"]
    assert telegram["chat_id"] == int(chat_id)  # an integer, not a string
    assert telegram["bot_token_file"] == "/tmp/telegram_bot_token"
    assert "bot_token" not in telegram


@pytest.mark.parametrize("token, chat_id", [
    (TOKEN, ""), ("", CHAT_ID), (TOKEN, "@channel"), (TOKEN, "0"), (TOKEN, "-"),
    (TOKEN, "12a"), (TOKEN, "1/;e"), (TOKEN, "1\n2"),
])
@pytest.mark.parametrize("webhook, expected", [
    ("", "alertmanager.no-webhook.yml"), (WEBHOOK, "alertmanager.yml"),
])
def test_unusable_telegram_setting_keeps_the_previous_path(start, token, chat_id, webhook, expected):
    config, files, log = start(token, chat_id, webhook)
    assert config == CONFIGS / expected
    assert "telegram_bot_token" not in files
    assert "Telegram is off" in log


def test_compose_runs_the_script_with_optional_variables():
    compose = yaml.safe_load((ROOT / "docker-compose.monitoring.yml").read_text("utf-8"))
    service = compose["services"]["alertmanager"]
    assert service["entrypoint"] == ["/bin/sh", "/etc/alertmanager/start.sh"]
    assert "command" not in service
    assert set(service["environment"]) == {f"{name}=${{{name}:-}}" for name in VARIABLES}
    mounted = {Path(volume.split(":")[0]).name for volume in service["volumes"]
               if volume.startswith("./")}
    assert mounted == {path.name for path in CONFIGS.iterdir()}
    sample = (ROOT / ".env.sample").read_text("utf-8").splitlines()
    assert all(f"{name}=" in sample for name in VARIABLES)  # documented, and without a value
