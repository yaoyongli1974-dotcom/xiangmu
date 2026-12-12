#!/usr/bin/env bash
# Restore a logical backup into a NEW, clean database and run acceptance
# checks. Refuses to overwrite a non-empty database unless --force.
#
# Usage:
#   RESTORE_ADMIN_URL=postgresql://postgres:***@host:5432/postgres \
#     restore.sh <new_db> --from /backups/xiangmu-....dump[.age] [--force] [--no-verify]
#
# Required:
#   ADMIN url via RESTORE_ADMIN_URL (or RESTORE_ADMIN_DATABASE_URL / DATABASE_URL).
#   It must be a superuser (or a role able to CREATE DATABASE and restore DDL).
# Optional:
#   RESTORE_DB_OWNER (default migration_owner)
#   APP_RUNTIME_URL   target URL as app_runtime; otherwise SET ROLE is used
#   AGE_IDENTITY_FILE for encrypted backups
#   LOG_FILE          default <backup dir>/restore-<stamp>.log
#   RESTORE_REPORT    default <backup dir>/restore-<new_db>-<stamp>.json
#
# stdout: key=value summary. Human logs: stderr + log file.
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib/common.sh
source "${SCRIPT_DIR}/../lib/common.sh"

NEW_DB="${1:-}"
[ -n "${NEW_DB}" ] || die "usage: $0 <new_db> --from <backup> [--force] [--no-verify]"
shift

FROM=""
FORCE=0
RUN_VERIFY=1
while [ "$#" -gt 0 ]; do
  case "$1" in
    --from) FROM="${2:?}"; shift 2 ;;
    --force) FORCE=1; shift ;;
    --no-verify) RUN_VERIFY=0; shift ;;
    -h | --help) sed -n '2,22p' "$0"; exit 0 ;;
    *) die "unknown argument: $1" ;;
  esac
done

validate_db_name "${NEW_DB}"
[ -n "${FROM}" ] || die "--from <backup-file> is required"
[ -f "${FROM}" ] || die "backup file not found: ${FROM}"

ADMIN_URL="${RESTORE_ADMIN_URL:-${RESTORE_ADMIN_DATABASE_URL:-${DATABASE_URL:-}}}"
[ -n "${ADMIN_URL}" ] || die "RESTORE_ADMIN_URL (superuser maintenance URL) is required"
ADMIN_URL="$(normalize_pg_url "${ADMIN_URL}")"
RESTORE_DB_OWNER="${RESTORE_DB_OWNER:-migration_owner}"
[[ "${RESTORE_DB_OWNER}" =~ ^[a-zA-Z_][a-zA-Z0-9_]*$ ]] || die "invalid RESTORE_DB_OWNER: ${RESTORE_DB_OWNER}"
APP_URL="${APP_RUNTIME_URL:-}"
LOG_FILE="${LOG_FILE:-$(dirname "${FROM}")/restore-${NEW_DB}-$(date -u +%Y%m%dT%H%M%SZ).log}"
mkdir -p "$(dirname "${LOG_FILE}")"
trap on_err ERR
require_cmd psql
require_cmd pg_restore
require_cmd sha256sum

START_MS="$(now_ms)"
MAINT_DB="${RESTORE_MAINTENANCE_DB:-postgres}"
MAINT_URL="$(url_with_db "${ADMIN_URL}" "${MAINT_DB}")"
TARGET_URL="$(url_with_db "${ADMIN_URL}" "${NEW_DB}")"

log INFO "restore target=${NEW_DB} owner=${RESTORE_DB_OWNER} source=${FROM}"
psql_scalar "${MAINT_URL}" "SELECT 1" >/dev/null || die "cannot connect to maintenance database"
IS_SUPER="$(psql_scalar "${MAINT_URL}" "SELECT rolsuper FROM pg_roles WHERE rolname = current_user")"
if [ "${IS_SUPER}" != "t" ]; then
  die "restore admin must be superuser (current role is not); use RESTORE_ADMIN_URL"
fi
OWNER_EXISTS="$(psql_scalar "${MAINT_URL}" "SELECT 1 FROM pg_roles WHERE rolname = '${RESTORE_DB_OWNER}'")"
[ "${OWNER_EXISTS}" = "1" ] || die "database owner role does not exist: ${RESTORE_DB_OWNER}"

# --- checksum (on the stored artifact, before decrypt) ----------------------
SHA_OK=false
if [ -f "${FROM}.sha256" ]; then
  log INFO "verifying sha256: ${FROM}.sha256"
  (cd "$(dirname "${FROM}")" && sha256sum --check "$(basename "${FROM}.sha256")")
  SHA_OK=true
else
  log WARN "backup has no .sha256 sidecar; continuing without checksum"
fi

ARCHIVE="${FROM}"
DECRYPTED=""
cleanup() {
  if [ -n "${DECRYPTED}" ]; then rm -f "${DECRYPTED}"; fi
}
trap cleanup EXIT
if [[ "${FROM}" == *.age ]]; then
  require_cmd age
  [ -n "${AGE_IDENTITY_FILE:-}" ] || die "AGE_IDENTITY_FILE is required for encrypted backups"
  DECRYPTED="$(mktemp "${TMPDIR:-/tmp}/xm-restore-XXXXXX.dump")"
  log INFO "decrypting backup"
  age --decrypt --identity "${AGE_IDENTITY_FILE}" --output "${DECRYPTED}" "${FROM}"
  ARCHIVE="${DECRYPTED}"
fi

# --- existing database policy ----------------------------------------------
EXISTS="$(psql_scalar "${MAINT_URL}" "SELECT 1 FROM pg_database WHERE datname = '${NEW_DB}'")"
if [ "${EXISTS}" = "1" ]; then
  EXISTING_TABLES="$(psql_scalar "${TARGET_URL}" "
    SELECT count(*) FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
      AND n.nspname NOT LIKE 'pg_toast%' AND n.nspname NOT LIKE 'pg_temp%'
      AND c.relkind IN ('r', 'p')")"
  log WARN "database ${NEW_DB} exists with ${EXISTING_TABLES} tables"
  if [ "${EXISTING_TABLES}" -gt 0 ] && [ "${FORCE}" -ne 1 ]; then
    die "refusing to restore over non-empty database ${NEW_DB}; pass --force to drop it"
  fi
  if [ "${FORCE}" -eq 1 ]; then
    log WARN "--force: terminating connections and dropping ${NEW_DB}"
    psql_scalar "${MAINT_URL}" "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${NEW_DB}' AND pid <> pg_backend_pid()" >/dev/null
    psql_scalar "${MAINT_URL}" "DROP DATABASE \"${NEW_DB}\"" >/dev/null
    EXISTS=0
  else
    # Empty database is acceptable: drop and recreate for a clean target.
    log INFO "existing database is empty; recreating"
    psql_scalar "${MAINT_URL}" "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${NEW_DB}' AND pid <> pg_backend_pid()" >/dev/null
    psql_scalar "${MAINT_URL}" "DROP DATABASE \"${NEW_DB}\"" >/dev/null
    EXISTS=0
  fi
fi

log INFO "creating clean database ${NEW_DB} owned by ${RESTORE_DB_OWNER}"
psql_scalar "${MAINT_URL}" "CREATE DATABASE \"${NEW_DB}\" OWNER \"${RESTORE_DB_OWNER}\"" >/dev/null

# --- restore ----------------------------------------------------------------
log INFO "pg_restore --exit-on-error (RLS is enabled in post-data, after COPY)"
RESTORE_ARGS=(--dbname "${TARGET_URL}" --exit-on-error --verbose)
if [ -n "${RESTORE_ROLE:-}" ]; then
  RESTORE_ARGS+=(--role "${RESTORE_ROLE}")
fi
pg_restore "${RESTORE_ARGS[@]}" "${ARCHIVE}" 2> >(while IFS= read -r line; do log INFO "pg_restore: ${line}"; done)
RESTORE_MS=$(( $(now_ms) - START_MS ))
log INFO "restore finished in ${RESTORE_MS}ms"

# --- post-restore acceptance ------------------------------------------------
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
RESTORE_REPORT="${RESTORE_REPORT:-$(dirname "${FROM}")/restore-${NEW_DB}-${STAMP}.json}"
VERIFY_STATUS="skipped"
if [ "${RUN_VERIFY}" -eq 1 ]; then
  log INFO "running verify_restore.sh"
  VERIFY_ARGS=(--url "${TARGET_URL}" --require-sample --json-out "${RESTORE_REPORT}")
  if [ -n "${APP_URL}" ]; then
    VERIFY_ARGS+=(--app-url "${APP_URL}")
  fi
  if [ -n "${EXPECTED_ALEMBIC_VERSION:-}" ]; then
    VERIFY_ARGS+=(--expected-version "${EXPECTED_ALEMBIC_VERSION}")
  fi
  if LOG_FILE="${LOG_FILE}" bash "${SCRIPT_DIR}/verify_restore.sh" "${VERIFY_ARGS[@]}"; then
    VERIFY_STATUS="pass"
  else
    VERIFY_STATUS="fail"
    log ERROR "post-restore verification failed"
  fi
fi

TOTAL_MS=$(( $(now_ms) - START_MS ))
log INFO "restore report: ${RESTORE_REPORT}"
printf 'RESTORE_DATABASE=%s\n' "${NEW_DB}"
printf 'RESTORE_SHA256_OK=%s\n' "${SHA_OK}"
printf 'RESTORE_VERIFY=%s\n' "${VERIFY_STATUS}"
printf 'RESTORE_REPORT=%s\n' "${RESTORE_REPORT}"
printf 'RESTORE_TOTAL_MS=%s\n' "${TOTAL_MS}"

[ "${VERIFY_STATUS}" != "fail" ] || exit 1
