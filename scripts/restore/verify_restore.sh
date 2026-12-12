#!/usr/bin/env bash
# Post-restore acceptance checks. Reads the restored database, compares
# expected vs actual, and exits non-zero on any required mismatch.
#
# Usage:
#   verify_restore.sh --url postgresql://admin@host:5432/newdb [options]
#
# Options:
#   --url URL                 target DB (default: DATABASE_URL)
#   --app-url URL             connect as app_runtime (default: target URL + SET ROLE app_runtime)
#   --expected-version REV    require this alembic revision
#   --min-tables N            default 1
#   --min-rls N               default 1
#   --min-policies N          default 1
#   --tenant-table NAME       override tenant table discovery
#   --probe-table NAME        override tenant-scoped table for isolation probe
#   --require-sample          fail when no cross-tenant sample can be built
#   --strict-rls              fail when a public table with tenant_id lacks RLS
#   --json-out PATH           write machine-readable report
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib/common.sh
source "${SCRIPT_DIR}/../lib/common.sh"

TARGET_URL="${DATABASE_URL:-}"
APP_URL=""
EXPECTED_VERSION="${EXPECTED_ALEMBIC_VERSION:-}"
MIN_TABLES=1
MIN_RLS=1
MIN_POLICIES=1
TENANT_TABLE=""
PROBE_TABLE=""
REQUIRE_SAMPLE=0
STRICT_RLS=0
JSON_OUT=""

while [ "$#" -gt 0 ]; do
  case "$1" in
    --url) TARGET_URL="${2:?}"; shift 2 ;;
    --app-url) APP_URL="${2:?}"; shift 2 ;;
    --expected-version) EXPECTED_VERSION="${2:?}"; shift 2 ;;
    --min-tables) MIN_TABLES="${2:?}"; shift 2 ;;
    --min-rls) MIN_RLS="${2:?}"; shift 2 ;;
    --min-policies) MIN_POLICIES="${2:?}"; shift 2 ;;
    --tenant-table) TENANT_TABLE="${2:?}"; shift 2 ;;
    --probe-table) PROBE_TABLE="${2:?}"; shift 2 ;;
    --require-sample) REQUIRE_SAMPLE=1; shift ;;
    --strict-rls) STRICT_RLS=1; shift ;;
    --json-out) JSON_OUT="${2:?}"; shift 2 ;;
    -h | --help) sed -n '2,25p' "$0"; exit 0 ;;
    *) die "unknown argument: $1" ;;
  esac
done

[ -n "${TARGET_URL}" ] || die "--url or DATABASE_URL is required"
TARGET_URL="$(normalize_pg_url "${TARGET_URL}")"
if [ -n "${APP_URL}" ]; then APP_URL="$(normalize_pg_url "${APP_URL}")"; fi
LOG_FILE="${LOG_FILE:-${TMPDIR:-/tmp}/xm-verify-restore.log}"
trap on_err ERR
require_cmd psql

START_MS="$(now_ms)"
FAILURES=0
CHECKS=()
add_check() {
  local name="$1" expected="$2" actual="$3" status="$4"
  CHECKS+=("$(printf '{"name":"%s","expected":"%s","actual":"%s","status":"%s"}' \
    "$(json_escape "${name}")" "$(json_escape "${expected}")" \
    "$(json_escape "${actual}")" "${status}")")
  printf '%-26s %-6s expected=%s actual=%s\n' "${name}" "${status}" "${expected}" "${actual}"
  if [ "${status}" = "fail" ]; then FAILURES=$((FAILURES + 1)); fi
}

log INFO "verifying restored database"
psql_scalar "${TARGET_URL}" "SELECT 1" >/dev/null || die "cannot connect to target database"

# --- 1. Alembic revision ----------------------------------------------------
VERSION_PRESENT="$(psql_scalar "${TARGET_URL}" "SELECT CASE WHEN to_regclass('public.alembic_version') IS NULL THEN 0 ELSE 1 END")"
if [ "${VERSION_PRESENT}" = "1" ]; then
  ACTUAL_VERSION="$(psql_scalar "${TARGET_URL}" "SELECT coalesce(max(version_num), '') FROM alembic_version")"
  if [ -n "${EXPECTED_VERSION}" ]; then
    if [ "${ACTUAL_VERSION}" = "${EXPECTED_VERSION}" ]; then
      add_check "alembic_version" "${EXPECTED_VERSION}" "${ACTUAL_VERSION}" pass
    else
      add_check "alembic_version" "${EXPECTED_VERSION}" "${ACTUAL_VERSION}" fail
    fi
  else
    add_check "alembic_version" "present" "${ACTUAL_VERSION:-<empty>}" pass
  fi
else
  if [ -n "${EXPECTED_VERSION}" ]; then
    add_check "alembic_version" "${EXPECTED_VERSION}" "<table missing>" fail
  else
    add_check "alembic_version" "not required" "<table missing>" skip
  fi
fi

# --- 2/3/4. Table + RLS + policy counts ------------------------------------
TABLE_COUNT="$(public_table_count "${TARGET_URL}")"
if [ "${TABLE_COUNT}" -ge "${MIN_TABLES}" ]; then
  add_check "public_tables" ">=${MIN_TABLES}" "${TABLE_COUNT}" pass
else
  add_check "public_tables" ">=${MIN_TABLES}" "${TABLE_COUNT}" fail
fi

read -r RLS_ENABLED RLS_FORCED POLICY_COUNT <<<"$(rls_counts "${TARGET_URL}")"
if [ "${RLS_ENABLED}" -ge "${MIN_RLS}" ]; then
  add_check "rls_enabled_tables" ">=${MIN_RLS}" "${RLS_ENABLED}" pass
else
  add_check "rls_enabled_tables" ">=${MIN_RLS}" "${RLS_ENABLED}" fail
fi
FORCE_STATUS=pass
if [ "${RLS_FORCED}" -lt "${RLS_ENABLED}" ]; then
  # Not every table must be forced (e.g. audit), but report the gap.
  FORCE_STATUS=warn
fi
add_check "rls_forced_tables" "info" "${RLS_FORCED}" "${FORCE_STATUS}"
if [ "${POLICY_COUNT}" -ge "${MIN_POLICIES}" ]; then
  add_check "rls_policies" ">=${MIN_POLICIES}" "${POLICY_COUNT}" pass
else
  add_check "rls_policies" ">=${MIN_POLICIES}" "${POLICY_COUNT}" fail
fi

MISSING_RLS="$(psql_scalar "${TARGET_URL}" "
  SELECT coalesce(count(*), 0)
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public'
    AND c.relkind IN ('r', 'p')
    AND NOT c.relrowsecurity
    AND EXISTS (
      SELECT 1 FROM information_schema.columns col
      WHERE col.table_schema = 'public' AND col.table_name = c.relname
        AND col.column_name = 'tenant_id'
    );")"
if [ "${MISSING_RLS}" = "0" ]; then
  add_check "tenant_tables_without_rls" "0" "${MISSING_RLS}" pass
else
  if [ "${STRICT_RLS}" = "1" ]; then
    add_check "tenant_tables_without_rls" "0" "${MISSING_RLS}" fail
  else
    add_check "tenant_tables_without_rls" "0" "${MISSING_RLS}" warn
  fi
fi

# --- 5. Tenant isolation sample -------------------------------------------
ISOLATION_STATUS="skip"
TENANT_A=""
TENANT_B=""
A_ROWS=""
B_ROWS_AS_A=""
SAMPLE_TABLE=""
if [ -z "${TENANT_TABLE}" ]; then
  TENANT_TABLE="$(psql_scalar "${TARGET_URL}" "
    SELECT table_name FROM information_schema.columns
    WHERE table_schema = 'public' AND column_name = 'id'
      AND table_name IN ('tenants', 'tenant')
    ORDER BY CASE table_name WHEN 'tenants' THEN 0 ELSE 1 END
    LIMIT 1")"
fi
if [ -n "${TENANT_TABLE}" ]; then
  mapfile -t TENANT_IDS < <(psql_scalar "${TARGET_URL}" \
    "SELECT id::text FROM \"${TENANT_TABLE}\" ORDER BY id LIMIT 2")
  TENANT_A="${TENANT_IDS[0]:-}"
  TENANT_B="${TENANT_IDS[1]:-}"
fi

if [ -z "${PROBE_TABLE}" ]; then
  CANDIDATES="$(psql_scalar "${TARGET_URL}" "
    SELECT DISTINCT c.relname
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    JOIN information_schema.columns col
      ON col.table_schema = 'public' AND col.table_name = c.relname
    WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
      AND c.relrowsecurity AND col.column_name = 'tenant_id'
      AND c.relname NOT IN ('tenants', 'tenant')
    ORDER BY c.relname")"
  if [ -n "${TENANT_A}" ] && [ -n "${TENANT_B}" ]; then
    while IFS= read -r candidate; do
      [ -n "${candidate}" ] || continue
      ca="$(psql_scalar "${TARGET_URL}" "SELECT count(*) FROM \"${candidate}\" WHERE tenant_id = '${TENANT_A}'")"
      cb="$(psql_scalar "${TARGET_URL}" "SELECT count(*) FROM \"${candidate}\" WHERE tenant_id = '${TENANT_B}'")"
      if [ "${ca}" -gt 0 ] && [ "${cb}" -gt 0 ]; then
        PROBE_TABLE="${candidate}"
        break
      fi
    done <<<"${CANDIDATES}"
  fi
fi

if [ -n "${PROBE_TABLE}" ] && [ -n "${TENANT_A}" ] && [ -n "${TENANT_B}" ]; then
  SAMPLE_TABLE="${PROBE_TABLE}"
  if [ -n "${APP_URL}" ]; then
    ISO_CONN="${APP_URL}"
    ISO_PREFIX=""
  else
    ISO_CONN="${TARGET_URL}"
    ISO_PREFIX="SET ROLE app_runtime;"
  fi
  ISO_OUT="$(psql "${ISO_CONN}" -X -q -A -t -v ON_ERROR_STOP=1 --single-transaction <<SQL
${ISO_PREFIX}
SET LOCAL app.tenant_id = '${TENANT_A}';
SELECT count(*) FROM "${PROBE_TABLE}" WHERE tenant_id = '${TENANT_B}';
SELECT count(*) FROM "${PROBE_TABLE}" WHERE tenant_id = '${TENANT_A}';
SQL
)"
  B_ROWS_AS_A="$(printf '%s\n' "${ISO_OUT}" | sed -n '1p')"
  A_ROWS="$(printf '%s\n' "${ISO_OUT}" | sed -n '2p')"
  if [ "${B_ROWS_AS_A}" = "0" ] && [ "${A_ROWS:-0}" -gt 0 ]; then
    ISOLATION_STATUS="pass"
  else
    ISOLATION_STATUS="fail"
    FAILURES=$((FAILURES + 1))
  fi
  printf '%-26s %-6s table=%s tenant_a=%s visible_b=%s visible_a=%s\n' \
    "cross_tenant_isolation" "${ISOLATION_STATUS}" "${PROBE_TABLE}" "${TENANT_A}" "${B_ROWS_AS_A}" "${A_ROWS}"
else
  if [ "${REQUIRE_SAMPLE}" = "1" ]; then
    ISOLATION_STATUS="fail"
    FAILURES=$((FAILURES + 1))
    log ERROR "no cross-tenant sample available (tenants=${TENANT_A:-none},${TENANT_B:-none} probe=${PROBE_TABLE:-none})"
  else
    log WARN "cross-tenant sample skipped: need two tenants and a tenant-scoped RLS table with rows"
  fi
  printf '%-26s %-6s %s\n' "cross_tenant_isolation" "${ISOLATION_STATUS}" "insufficient data"
fi

TOTAL_MS=$(( $(now_ms) - START_MS ))
RESULT="pass"
if [ "${FAILURES}" -gt 0 ]; then RESULT="fail"; fi

JSON="{
  \"service\": \"xiangmu\",
  \"kind\": \"restore-verification\",
  \"checked_at\": \"$(date -u +%Y-%m-%dT%H:%M:%SZ)\",
  \"database\": \"$(json_escape "$(redact_url "${TARGET_URL}")")\",
  \"checks\": [$(IFS=,; printf '%s' "${CHECKS[*]}")],
  \"isolation\": {
    \"tenant_table\": \"$(json_escape "${TENANT_TABLE}")\",
    \"probe_table\": \"$(json_escape "${SAMPLE_TABLE}")\",
    \"tenant_a\": \"$(json_escape "${TENANT_A}")\",
    \"tenant_b\": \"$(json_escape "${TENANT_B}")\",
    \"rows_visible_for_a\": $(if [ -n "${A_ROWS}" ]; then printf '%s' "${A_ROWS}"; else printf 'null'; fi),
    \"b_rows_visible_as_a\": $(if [ -n "${B_ROWS_AS_A}" ]; then printf '%s' "${B_ROWS_AS_A}"; else printf 'null'; fi),
    \"status\": \"${ISOLATION_STATUS}\"
  },
  \"failures\": ${FAILURES},
  \"duration_ms\": ${TOTAL_MS},
  \"result\": \"${RESULT}\"
}"

if [ -n "${JSON_OUT}" ]; then
  mkdir -p "$(dirname "${JSON_OUT}")"
  printf '%s\n' "${JSON}" >"${JSON_OUT}"
  log INFO "wrote ${JSON_OUT}"
fi
log INFO "verification result=${RESULT} failures=${FAILURES} duration_ms=${TOTAL_MS}"
printf '%s\n' "${JSON}"
[ "${RESULT}" = "pass" ] || exit 1
