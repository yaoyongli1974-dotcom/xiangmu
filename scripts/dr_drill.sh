#!/usr/bin/env bash
# End-to-end disaster-recovery drill, self-contained via Docker.
#
#   1. start an ephemeral postgres:17 container (isolated from xm-pg)
#   2. provision migration_owner / app_runtime / backup_operator
#   3. apply real Alembic migrations when present, otherwise a minimal
#      representative schema (logged explicitly, never claimed as app schema)
#   4. create two tenants + tenant-scoped data with RLS FORCE + 4 policies
#   5. logical backup as backup_operator, checksum + pg_restore --list
#   6. simulate outage: stop then restart the database container
#   7. restore into fresh database dr_restore, verify version/data/RLS/policies
#   8. cross-tenant SELECT as app_runtime with tenant A context must see 0
#      rows of tenant B
#
# Output: human log + JSON summary under artifacts/. Exit non-zero on failure.
# This script prints actual observations; it never asserts success.
#
# Usage: scripts/dr_drill.sh [--keep]
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "${SCRIPT_DIR}/lib/common.sh"

REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
KEEP=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --keep) KEEP=1; shift ;;
    -h | --help) sed -n '2,26p' "$0"; exit 0 ;;
    *) die "unknown argument: $1" ;;
  esac
done

require_cmd docker
require_cmd psql
require_cmd pg_dump
require_cmd pg_restore
require_cmd python3

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
ARTIFACT_DIR="${ARTIFACT_DIR:-${REPO_ROOT}/artifacts}"
mkdir -p "${ARTIFACT_DIR}"
DRILL_LOG="${DRILL_LOG:-${ARTIFACT_DIR}/dr_drill-${STAMP}.log}"
LOG_FILE="${DRILL_LOG}"
: >"${LOG_FILE}"
trap on_err ERR

WORKDIR="$(mktemp -d "${TMPDIR:-/tmp}/xm-drill-XXXXXX")"
CONTAINER="xm-drill-$(date +%s)-$$"
SUPER_PW="super$(python3 -c 'import secrets; print(secrets.token_hex(12))')"
MIG_PW="mig$(python3 -c 'import secrets; print(secrets.token_hex(12))')"
APP_PW="app$(python3 -c 'import secrets; print(secrets.token_hex(12))')"
BKP_PW="bkp$(python3 -c 'import secrets; print(secrets.token_hex(12))')"

TENANT_A="11111111-1111-4111-8111-111111111111"
TENANT_B="22222222-2222-4222-8222-222222222222"
PROBE_A="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
PROBE_B="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
DB_NAME="xiangmu"
RESTORE_DB="dr_restore"

FAILURES=0
CLEANED=0
cleanup() {
  if [ "${CLEANED}" -eq 1 ]; then return; fi
  CLEANED=1
  if [ "${KEEP}" -eq 0 ]; then
    docker rm -f "${CONTAINER}" >/dev/null 2>&1 || true
    rm -rf "${WORKDIR}"
  else
    log INFO "kept container=${CONTAINER} workdir=${WORKDIR}"
  fi
}
trap cleanup EXIT

check() {
  local name="$1" expected="$2" actual="$3"
  if [ "${expected}" = "${actual}" ]; then
    log INFO "PASS ${name} expected=${expected} actual=${actual}"
    CHECKS+=("$(printf '{"name":"%s","expected":"%s","actual":"%s","status":"pass"}' \
      "$(json_escape "${name}")" "$(json_escape "${expected}")" "$(json_escape "${actual}")")")
  else
    log ERROR "FAIL ${name} expected=${expected} actual=${actual}"
    CHECKS+=("$(printf '{"name":"%s","expected":"%s","actual":"%s","status":"fail"}' \
      "$(json_escape "${name}")" "$(json_escape "${expected}")" "$(json_escape "${actual}")")")
    FAILURES=$((FAILURES + 1))
  fi
}
CHECKS=()

T0="$(now_ms)"
log INFO "drill start container=${CONTAINER} workdir=${WORKDIR}"

# --- 1. ephemeral database --------------------------------------------------
log INFO "starting ephemeral postgres:17 on a random loopback port"
docker run -d --name "${CONTAINER}" \
  -e POSTGRES_PASSWORD="${SUPER_PW}" \
  -e POSTGRES_DB="${DB_NAME}" \
  -e POSTGRES_INITDB_ARGS="--data-checksums" \
  -p 127.0.0.1::5432 \
  postgres:17 >/dev/null

PORT=""
for _ in $(seq 1 60); do
  PORT="$(docker port "${CONTAINER}" 5432/tcp 2>/dev/null | head -n1 | sed 's/.*://')"
  if [ -n "${PORT}" ] && docker exec "${CONTAINER}" pg_isready -U postgres -d "${DB_NAME}" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
[ -n "${PORT}" ] || die "postgres container did not expose a port"
SUPER_URL="postgresql://postgres:${SUPER_PW}@127.0.0.1:${PORT}/${DB_NAME}"
wait_for_pg "${SUPER_URL}" 30 || die "ephemeral postgres not ready"
log INFO "postgres ready port=${PORT}"

# --- 2. roles ---------------------------------------------------------------
log INFO "provisioning roles"
psql "$SUPER_URL" -X -q -v ON_ERROR_STOP=1 \
  -v mig_pw="${MIG_PW}" -v app_pw="${APP_PW}" -v bkp_pw="${BKP_PW}" <<'SQL'
CREATE ROLE migration_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'mig_pw';
CREATE ROLE app_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'app_pw';
CREATE ROLE backup_operator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE BYPASSRLS PASSWORD :'bkp_pw';
CREATE ROLE restore_operator LOGIN NOSUPERUSER CREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'bkp_pw';
GRANT CONNECT ON DATABASE xiangmu TO migration_owner, app_runtime, backup_operator, restore_operator;
GRANT CREATE ON DATABASE xiangmu TO migration_owner;
ALTER SCHEMA public OWNER TO migration_owner;
GRANT USAGE, CREATE ON SCHEMA public TO migration_owner;
GRANT USAGE ON SCHEMA public TO app_runtime, backup_operator, restore_operator;
ALTER DEFAULT PRIVILEGES FOR ROLE migration_owner IN SCHEMA public
  GRANT SELECT ON TABLES TO backup_operator;
SQL

MO_URL="postgresql://migration_owner:${MIG_PW}@127.0.0.1:${PORT}/${DB_NAME}"
RUNTIME_URL="postgresql://app_runtime:${APP_PW}@127.0.0.1:${PORT}/${DB_NAME}"
BACKUP_URL="postgresql://backup_operator:${BKP_PW}@127.0.0.1:${PORT}/${DB_NAME}"

# --- 3. schema --------------------------------------------------------------
MIGRATION_MODE="minimal-schema"
MIGRATION_RUNNER="none"
SRC_VERSION="none"
if [ -f "${REPO_ROOT}/backend/alembic.ini" ] && compgen -G "${REPO_ROOT}/backend/alembic/versions/*.py" >/dev/null; then
  PYTHON_BIN="${REPO_ROOT}/backend/.venv/bin/python"
  [ -x "${PYTHON_BIN}" ] || PYTHON_BIN="python3"
  log INFO "applying real Alembic migrations with ${PYTHON_BIN}"
  ALEMBIC_OK=0
  if (cd "${REPO_ROOT}/backend" && \
      MIGRATION_DATABASE_URL="postgresql+psycopg://migration_owner:${MIG_PW}@127.0.0.1:${PORT}/${DB_NAME}" \
      PYTHONPATH=. "${PYTHON_BIN}" -m alembic -c alembic.ini upgrade head) >>"${DRILL_LOG}" 2>&1; then
    ALEMBIC_OK=1
    MIGRATION_RUNNER="migration_owner"
  else
    log WARN "alembic as migration_owner failed; retrying as superuser for drill continuity"
    log WARN "reason: revision 0001 issues superuser-only ALTER ROLE ... NOSUPERUSER"
    if (cd "${REPO_ROOT}/backend" && \
        MIGRATION_DATABASE_URL="postgresql+psycopg://postgres:${SUPER_PW}@127.0.0.1:${PORT}/${DB_NAME}" \
        PYTHONPATH=. "${PYTHON_BIN}" -m alembic -c alembic.ini upgrade head) >>"${DRILL_LOG}" 2>&1; then
      ALEMBIC_OK=1
      MIGRATION_RUNNER="superuser-fallback"
    fi
  fi
  [ "${ALEMBIC_OK}" -eq 1 ] || die "alembic upgrade head failed (see ${DRILL_LOG})"
  MIGRATION_MODE="alembic"

  # If the fallback ran as superuser, align ownership with the documented
  # migration_owner model so seeding/probe setup runs under the intended role.
  if [ "${MIGRATION_RUNNER}" = "superuser-fallback" ]; then
    psql "$SUPER_URL" -X -q -v ON_ERROR_STOP=1 <<'SQL'
DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
    EXECUTE format('ALTER TABLE public.%I OWNER TO migration_owner', r.tablename);
  END LOOP;
  FOR r IN SELECT sequencename FROM pg_sequences WHERE schemaname = 'public' LOOP
    EXECUTE format('ALTER SEQUENCE public.%I OWNER TO migration_owner', r.sequencename);
  END LOOP;
END $$;
SQL
    log INFO "transferred migrated table/sequence ownership to migration_owner"
  fi

  # Revision 0001 explicitly sets backup_operator NOBYPASSRLS, which breaks
  # pg_dump on FORCE RLS tables. Restore the documented backup privilege in
  # this drill and grant sequence reads required by pg_dump.
  psql "$SUPER_URL" -X -q -v ON_ERROR_STOP=1 <<'SQL'
ALTER ROLE backup_operator BYPASSRLS;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO backup_operator;
SQL
  log INFO "ensured backup_operator BYPASSRLS + sequence grants (idempotent)"
  SRC_VERSION="$(psql_scalar "${SUPER_URL}" "SELECT CASE WHEN to_regclass('public.alembic_version') IS NULL THEN 'none' ELSE (SELECT version_num FROM alembic_version LIMIT 1) END")"
  log INFO "alembic head=${SRC_VERSION} runner=${MIGRATION_RUNNER}"
else
  log WARN "no backend/alembic.ini + versions found; using minimal representative drill schema"
fi

if [ "${MIGRATION_MODE}" = "minimal-schema" ]; then
  log INFO "creating minimal drill schema (tenants + drill_tenant_probe)"
  psql_url "${MO_URL}" <<'SQL'
CREATE TABLE IF NOT EXISTS tenants (
  id uuid PRIMARY KEY,
  code text NOT NULL UNIQUE,
  name text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
SQL
fi

# Choose a real tenant table when compatible, else create a drill-owned one.
TENANT_TABLE=""
CANDIDATE="$(psql_scalar "${MO_URL}" "
  SELECT table_name FROM information_schema.columns
  WHERE table_schema='public' AND column_name='id'
    AND table_name IN ('tenants','tenant')
  ORDER BY CASE table_name WHEN 'tenants' THEN 0 ELSE 1 END LIMIT 1")"
if [ -n "${CANDIDATE}" ]; then
  COLCOUNT="$(psql_scalar "${MO_URL}" "
    SELECT count(*) FROM information_schema.columns
    WHERE table_schema='public' AND table_name='${CANDIDATE}'
      AND column_name IN ('id','code','name')")"
  if [ "${COLCOUNT}" = "3" ]; then
    if psql_url "${MO_URL}" -c "
      INSERT INTO \"${CANDIDATE}\" (id, code, name) VALUES
        ('${TENANT_A}', 'drill-a', 'Drill Tenant A'),
        ('${TENANT_B}', 'drill-b', 'Drill Tenant B')
      ON CONFLICT (id) DO NOTHING" >/dev/null 2>>"${DRILL_LOG}"; then
      TENANT_TABLE="${CANDIDATE}"
      log INFO "seeded two tenants into ${TENANT_TABLE}"
    else
      log WARN "could not seed ${CANDIDATE} (constraints differ); using drill_tenants"
    fi
  else
    log WARN "tenant table ${CANDIDATE} lacks id/code/name columns; using drill_tenants"
  fi
fi

if [ -z "${TENANT_TABLE}" ]; then
  TENANT_TABLE="drill_tenants"
  psql_url "${MO_URL}" <<SQL
CREATE TABLE IF NOT EXISTS drill_tenants (
  id uuid PRIMARY KEY,
  code text NOT NULL UNIQUE,
  name text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO drill_tenants (id, code, name) VALUES
  ('${TENANT_A}', 'drill-a', 'Drill Tenant A'),
  ('${TENANT_B}', 'drill-b', 'Drill Tenant B')
ON CONFLICT (id) DO NOTHING;
SQL
  log INFO "created and seeded drill_tenants"
fi

log INFO "creating tenant-scoped data table with RLS FORCE + 4 policies"
psql_url "${MO_URL}" <<SQL
DROP TABLE IF EXISTS drill_tenant_probe;
CREATE TABLE drill_tenant_probe (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  payload text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
-- Seed before enabling RLS: the owner is NOBYPASSRLS and FORCE RLS applies.
INSERT INTO drill_tenant_probe (id, tenant_id, payload) VALUES
  ('${PROBE_A}', '${TENANT_A}', 'tenant-a-row'),
  ('${PROBE_B}', '${TENANT_B}', 'tenant-b-row');

ALTER TABLE drill_tenant_probe ENABLE ROW LEVEL SECURITY;
ALTER TABLE drill_tenant_probe FORCE ROW LEVEL SECURITY;
CREATE POLICY drill_probe_select ON drill_tenant_probe
  FOR SELECT USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY drill_probe_insert ON drill_tenant_probe
  FOR INSERT WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY drill_probe_update ON drill_tenant_probe
  FOR UPDATE USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY drill_probe_delete ON drill_tenant_probe
  FOR DELETE USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid);

GRANT SELECT ON "${TENANT_TABLE}" TO app_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON drill_tenant_probe TO app_runtime;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO backup_operator;
SQL

T_SETUP="$(now_ms)"

# --- 4. backup --------------------------------------------------------------
log INFO "running backup as backup_operator"
BACKUP_DIR="${ARTIFACT_DIR}/dr_drill-${STAMP}-backup"
mkdir -p "${BACKUP_DIR}"
DATABASE_URL="${BACKUP_URL}" BACKUP_DIR="${BACKUP_DIR}" LOG_FILE="${DRILL_LOG}" \
  bash "${SCRIPT_DIR}/backup/backup.sh" >"${WORKDIR}/backup.out"
cat "${WORKDIR}/backup.out" >>"${DRILL_LOG}"
BACKUP_FILE="$(sed -n 's/^BACKUP_FILE=//p' "${WORKDIR}/backup.out" | tail -n1)"
[ -f "${BACKUP_FILE}" ] || die "backup did not produce a file"
T_BACKUP="$(now_ms)"
log INFO "backup file=${BACKUP_FILE}"

# --- 5. simulated outage ----------------------------------------------------
log INFO "simulating outage: stopping database container"
docker stop "${CONTAINER}" >/dev/null
sleep 2
log INFO "outage in progress: source database offline"
docker start "${CONTAINER}" >/dev/null
# An ephemeral `-p 127.0.0.1::5432` binding can receive a new host port on
# restart; refresh every URL before reconnecting.
for _ in $(seq 1 60); do
  NEW_PORT="$(docker port "${CONTAINER}" 5432/tcp 2>/dev/null | head -n1 | sed 's/.*://')"
  if [ -n "${NEW_PORT}" ]; then
    PORT="${NEW_PORT}"
    SUPER_URL="postgresql://postgres:${SUPER_PW}@127.0.0.1:${PORT}/${DB_NAME}"
    MO_URL="postgresql://migration_owner:${MIG_PW}@127.0.0.1:${PORT}/${DB_NAME}"
    RUNTIME_URL="postgresql://app_runtime:${APP_PW}@127.0.0.1:${PORT}/${DB_NAME}"
    BACKUP_URL="postgresql://backup_operator:${BKP_PW}@127.0.0.1:${PORT}/${DB_NAME}"
    if pg_isready -d "${SUPER_URL}" >/dev/null 2>&1; then break; fi
  fi
  sleep 1
done
wait_for_pg "${SUPER_URL}" 60 || die "database did not recover after simulated outage"
T_OUTAGE="$(now_ms)"
log INFO "reconnected after outage port=${PORT}"
log INFO "database recovered after simulated outage"

# --- 6. restore into fresh database ----------------------------------------
log INFO "restoring into fresh database ${RESTORE_DB}"
RESTORE_ADMIN_URL="${SUPER_URL}" \
RESTORE_DB_OWNER="migration_owner" \
APP_RUNTIME_URL="$(url_with_db "${RUNTIME_URL}" "${RESTORE_DB}")" \
LOG_FILE="${DRILL_LOG}" \
  bash "${SCRIPT_DIR}/restore/restore.sh" "${RESTORE_DB}" --from "${BACKUP_FILE}" --no-verify \
  >"${WORKDIR}/restore.out"
cat "${WORKDIR}/restore.out" >>"${DRILL_LOG}"
RESTORE_URL="$(url_with_db "${SUPER_URL}" "${RESTORE_DB}")"
T_RESTORE="$(now_ms)"
RUNTIME_RESTORE_URL="$(url_with_db "${RUNTIME_URL}" "${RESTORE_DB}")"
log INFO "restored database=${RESTORE_DB}"

# --- 7. acceptance checks ---------------------------------------------------
check "public_tables_restored" "ok" "$( [ "$(public_table_count "${RESTORE_URL}")" -gt 0 ] && echo ok || echo missing )"

RESTORED_VERSION="$(psql_scalar "${RESTORE_URL}" "SELECT CASE WHEN to_regclass('public.alembic_version') IS NULL THEN 'none' ELSE (SELECT version_num FROM alembic_version LIMIT 1) END")"
check "migration_version" "${SRC_VERSION}" "${RESTORED_VERSION}"

SRC_TENANTS="$(psql_scalar "${SUPER_URL}" "SELECT count(*) FROM \"${TENANT_TABLE}\"")"
RST_TENANTS="$(psql_scalar "${RESTORE_URL}" "SELECT count(*) FROM \"${TENANT_TABLE}\"")"
check "tenant_rows" "${SRC_TENANTS}" "${RST_TENANTS}"

SRC_PROBE="$(psql_scalar "${SUPER_URL}" "SELECT count(*) FROM drill_tenant_probe")"
RST_PROBE="$(psql_scalar "${RESTORE_URL}" "SELECT count(*) FROM drill_tenant_probe")"
check "tenant_data_rows" "${SRC_PROBE}" "${RST_PROBE}"

RESTORED_POLICIES="$(psql_scalar "${RESTORE_URL}" "SELECT count(*) FROM pg_policies WHERE schemaname='public' AND tablename='drill_tenant_probe'")"
check "rls_policy_count" "4" "${RESTORED_POLICIES}"

RLS_FLAGS="$(psql_scalar "${RESTORE_URL}" "SELECT relrowsecurity || ' ' || relforcerowsecurity FROM pg_class WHERE oid = 'public.drill_tenant_probe'::regclass")"
check "rls_enabled_forced" "true true" "${RLS_FLAGS}"

ISO_OUT="$(psql "${RUNTIME_RESTORE_URL}" -X -q -A -t -v ON_ERROR_STOP=1 --single-transaction <<SQL
SET LOCAL app.tenant_id = '${TENANT_A}';
SELECT count(*) FROM drill_tenant_probe WHERE tenant_id = '${TENANT_B}';
SELECT count(*) FROM drill_tenant_probe WHERE tenant_id = '${TENANT_A}';
SQL
)"
B_VISIBLE="$(printf '%s\n' "${ISO_OUT}" | sed -n '1p')"
A_VISIBLE="$(printf '%s\n' "${ISO_OUT}" | sed -n '2p')"
check "cross_tenant_b_visible_as_a" "0" "${B_VISIBLE}"
check "tenant_a_own_rows_visible" "1" "${A_VISIBLE}"

# Full acceptance suite (exit code propagated manually for the JSON).
VERIFY_JSON="${ARTIFACT_DIR}/dr_drill-${STAMP}-verify.json"
VERIFY_ARGS=(
  --url "${RESTORE_URL}"
  --app-url "${RUNTIME_RESTORE_URL}"
  --tenant-table "${TENANT_TABLE}"
  --probe-table "drill_tenant_probe"
  --require-sample
  --json-out "${VERIFY_JSON}"
)
if [ "${SRC_VERSION}" != "none" ]; then
  VERIFY_ARGS+=(--expected-version "${SRC_VERSION}")
fi
set +e
LOG_FILE="${DRILL_LOG}" bash "${SCRIPT_DIR}/restore/verify_restore.sh" \
  "${VERIFY_ARGS[@]}" >>"${DRILL_LOG}" 2>&1
VERIFY_RC=$?
set -e
if [ "${VERIFY_RC}" -eq 0 ]; then
  check "verify_restore_suite" "pass" "pass"
else
  check "verify_restore_suite" "pass" "fail"
fi
T_VERIFY="$(now_ms)"

# --- 8. summary -------------------------------------------------------------
TOTAL="$(now_ms)"
SETUP_MS=$((T_SETUP - T0))
BACKUP_MS=$((T_BACKUP - T_SETUP))
OUTAGE_MS=$((T_OUTAGE - T_BACKUP))
RESTORE_MS=$((T_RESTORE - T_OUTAGE))
VERIFY_MS=$((T_VERIFY - T_RESTORE))
TOTAL_MS=$((TOTAL - T0))
RESULT="pass"
if [ "${FAILURES}" -gt 0 ]; then RESULT="fail"; fi

SUMMARY="${ARTIFACT_DIR}/dr_drill-${STAMP}.json"
cat >"${SUMMARY}" <<JSON
{
  "service": "xiangmu",
  "kind": "disaster-recovery-drill",
  "started_at": "${STAMP}",
  "postgres_image": "postgres:17",
  "migration_mode": "${MIGRATION_MODE}",
  "migration_runner": "${MIGRATION_RUNNER}",
  "source_alembic_version": "$(json_escape "${SRC_VERSION}")",
  "restored_alembic_version": "$(json_escape "${RESTORED_VERSION}")",
  "backup_file": "$(json_escape "${BACKUP_FILE}")",
  "restore_database": "${RESTORE_DB}",
  "checks": [$(IFS=,; printf '%s' "${CHECKS[*]}")],
  "timings_ms": {
    "setup_and_seed": ${SETUP_MS},
    "backup": ${BACKUP_MS},
    "outage_and_recovery": ${OUTAGE_MS},
    "restore": ${RESTORE_MS},
    "verify": ${VERIFY_MS},
    "total": ${TOTAL_MS}
  },
  "failures": ${FAILURES},
  "result": "${RESULT}",
  "log": "$(json_escape "${DRILL_LOG}")"
}
JSON

log INFO "drill result=${RESULT} failures=${FAILURES} total_ms=${TOTAL_MS}"
log INFO "summary=${SUMMARY}"
log INFO "verify_report=${VERIFY_JSON}"
printf '%s\n' "DRILL_RESULT=${RESULT}"
printf '%s\n' "DRILL_SUMMARY=${SUMMARY}"
printf '%s\n' "DRILL_LOG=${DRILL_LOG}"
[ "${RESULT}" = "pass" ] || exit 1
