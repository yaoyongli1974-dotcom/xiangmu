#!/bin/sh
# v0.11.1 lightweight periodic alert-scan loop (no message queue / scheduler).
#
# Environment:
#   ALERT_SCAN_ENABLED          default true; set false/0 to disable automatic runs
#   ALERT_SCAN_INTERVAL_SECONDS default 3600 (must be an integer >= 1)
#   ALERT_SCAN_TRIGGER_TYPE     default scheduled
#
# The loop never overlaps cycles (it waits for the CLI process before sleeping).
# SIGTERM/SIGINT forward to the running child and exit cleanly.
set -eu

INTERVAL="${ALERT_SCAN_INTERVAL_SECONDS:-3600}"
ENABLED="${ALERT_SCAN_ENABLED:-true}"
TRIGGER_TYPE="${ALERT_SCAN_TRIGGER_TYPE:-scheduled}"
export ALERT_SCAN_TRIGGER_TYPE="$TRIGGER_TYPE"

echo_ts() {
  date -u +%Y-%m-%dT%H:%M:%SZ
}

case "$INTERVAL" in
  ''|*[!0-9]*)
    echo "invalid ALERT_SCAN_INTERVAL_SECONDS='$INTERVAL' (expected integer >= 1)" >&2
    exit 1
    ;;
esac
if [ "$INTERVAL" -lt 1 ]; then
  echo "invalid ALERT_SCAN_INTERVAL_SECONDS='$INTERVAL' (expected integer >= 1)" >&2
  exit 1
fi

child=""
stop_requested=0

stop() {
  stop_requested=1
  printf '{"ts":"%s","message":"business_alert_scan_loop_stopping"}\n' "$(echo_ts)"
  if [ -n "$child" ]; then
    kill -TERM "$child" 2>/dev/null || true
    wait "$child" 2>/dev/null || true
    child=""
  fi
  exit 0
}

trap stop TERM INT

while true; do
  if [ "$ENABLED" = "true" ] || [ "$ENABLED" = "1" ] || [ "$ENABLED" = "yes" ]; then
    python -m app.cli.business_alerts evaluate &
    child=$!
    wait "$child" || true
    child=""
  else
    printf '{"ts":"%s","message":"business_alert_scan_disabled"}\n' "$(echo_ts)"
  fi
  [ "$stop_requested" = "1" ] && exit 0
  sleep "$INTERVAL" &
  child=$!
  wait "$child" || true
  child=""
  [ "$stop_requested" = "1" ] && exit 0
done
