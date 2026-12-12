#!/usr/bin/env bash
# Probe /healthz and /readyz and assert their JSON payloads.
#
# Usage: healthcheck.sh [--base URL] [--health-path P] [--ready-path P]
#                       [--expect-health ok] [--expect-ready ready]
# Default base URL: http://localhost:${WEB_PORT:-8080}
set -Eeuo pipefail

BASE="${HEALTHCHECK_BASE_URL:-http://localhost:${WEB_PORT:-8080}}"
HEALTH_PATH="/healthz"
READY_PATH="/readyz"
EXPECT_HEALTH="${EXPECT_HEALTH:-ok}"
EXPECT_READY="${EXPECT_READY:-ready}"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --base) BASE="${2:?}"; shift 2 ;;
    --health-path) HEALTH_PATH="${2:?}"; shift 2 ;;
    --ready-path) READY_PATH="${2:?}"; shift 2 ;;
    --expect-health) EXPECT_HEALTH="${2:?}"; shift 2 ;;
    --expect-ready) EXPECT_READY="${2:?}"; shift 2 ;;
    -h | --help) sed -n '2,7p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

command -v curl >/dev/null || { echo "FAIL: curl not found" >&2; exit 1; }
command -v python3 >/dev/null || { echo "FAIL: python3 not found" >&2; exit 1; }
BASE="${BASE%/}"

probe() {
  local path="$1" expected="$2" body
  if ! body="$(curl --fail --silent --show-error --max-time 5 "${BASE}${path}")"; then
    echo "FAIL ${path}: request failed" >&2
    return 1
  fi
  if ! BODY="${body}" python3 - "${expected}" "${path}" <<'PY'
import json
import os
import sys

expected, path = sys.argv[1], sys.argv[2]
try:
    payload = json.loads(os.environ["BODY"])
except Exception as exc:  # noqa: BLE001 - CLI wants a clear failure
    raise SystemExit(f"FAIL {path}: invalid JSON ({exc})")
status = payload.get("status")
if status != expected:
    raise SystemExit(f"FAIL {path}: status={status!r}, expected={expected!r}, body={payload}")
print(f"PASS {path}: status={status}")
PY
  then
    return 1
  fi
}

STATUS=0
probe "${HEALTH_PATH}" "${EXPECT_HEALTH}" || STATUS=1
probe "${READY_PATH}" "${EXPECT_READY}" || STATUS=1
exit "${STATUS}"
