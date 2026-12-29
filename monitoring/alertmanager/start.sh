#!/bin/sh
# Entry point of the alertmanager container (docker-compose.monitoring.yml).
#
# Alertmanager does not expand environment variables in its config, so this script
# passes the secrets through files that only its own user can read, and picks the config:
#
#   ALERT_TELEGRAM_BOT_TOKEN and ALERT_TELEGRAM_CHAT_ID -> alertmanager.telegram.yml
#   ALERT_WEBHOOK_URL                                   -> alertmanager.yml (Slack)
#   neither                                             -> alertmanager.no-webhook.yml
#
# An unusable Telegram setting is reported and skipped: a container that restarts
# forever would lose the Slack notifications as well. No value is ever printed.
set -eu
umask 077

# Overridden only by orchestrator/tests/test_alertmanager_config.py.
config_dir="${ALERTMANAGER_CONFIG_DIR:-/etc/alertmanager}"
secret_dir="${ALERTMANAGER_SECRET_DIR:-/tmp}"
alertmanager="${ALERTMANAGER_BIN:-/bin/alertmanager}"

token="${ALERT_TELEGRAM_BOT_TOKEN:-}"
chat_id="${ALERT_TELEGRAM_CHAT_ID:-}"
webhook_url="${ALERT_WEBHOOK_URL:-}"

# A chat ID is a non-zero integer, negative for groups. "@channel" names are not supported
# by telegram_configs. The check also keeps the value from changing the config below.
is_chat_id() {
  digits="${1#-}"
  case "$digits" in
    '' | 0* | *[!0-9]*) return 1 ;;
  esac
}

if [ -n "$token" ] && is_chat_id "$chat_id"; then
  receiver=telegram
  config="$secret_dir/alertmanager.yml"
  printf '%s' "$token" > "$secret_dir/telegram_bot_token"
  # v0.26.0 has bot_token_file but no chat_id_file.
  sed "s/__ALERT_TELEGRAM_CHAT_ID__/$chat_id/" "$config_dir/alertmanager.telegram.yml" > "$config"
else
  if [ -n "$token$chat_id" ]; then
    echo "start.sh: Telegram is off: set ALERT_TELEGRAM_BOT_TOKEN and an integer ALERT_TELEGRAM_CHAT_ID" >&2
  fi
  if [ -n "$webhook_url" ]; then
    receiver=slack
    config="$config_dir/alertmanager.yml"
    printf '%s' "$webhook_url" > "$secret_dir/slack_api_url"
  else
    receiver=none
    config="$config_dir/alertmanager.no-webhook.yml"
  fi
fi

echo "start.sh: receiver=$receiver" >&2
unset ALERT_TELEGRAM_BOT_TOKEN ALERT_TELEGRAM_CHAT_ID ALERT_WEBHOOK_URL
exec "$alertmanager" --config.file="$config" --storage.path=/alertmanager
