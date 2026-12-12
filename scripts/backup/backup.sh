#!/usr/bin/env bash
# Logical PostgreSQL backup: custom-format dump, checksum, optional age
# encryption, verification via pg_restore --list, retention and JSON manifest.
#
# Required:
#   DATABASE_URL  libpq/SQLAlchemy URL. The role must be able to read every
#                 table; with FORCE RLS this means backup_operator (BYPASSRLS)
#                 or a superuser.
# Optional:
#   BACKUP_DIR (default: <repo>/backups)
#   BACKUP_RETENTION_DAYS (0 disables pruning)
#   BACKUP_COMPRESSION_LEVEL (0-9, default 6; custom format is compressed)
#   BACKUP_ENCRYPTION=none|age
#   AGE_RECIPIENT (required for age)
#   BACKUP_KEEP_PLAINTEXT=1 keep .dump alongside .dump.age
#   LOG_FILE (default: $BACKUP_DIR/backup.log)
#
# stdout is machine-readable key=value lines; human logs go to stderr + log file.
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib/common.sh
source "${SCRIPT_DIR}/../lib/common.sh"

REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
DATABASE_URL="${DATABASE_URL:-${BACKUP_DATABASE_URL:-}}"
[ -n "${DATABASE_URL}" ] || die "DATABASE_URL is required"
BACKUP_DIR="${BACKUP_DIR:-${REPO_ROOT}/backups}"
BACKUP_RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-0}"
BACKUP_COMPRESSION_LEVEL="${BACKUP_COMPRESSION_LEVEL:-6}"
BACKUP_ENCRYPTION="${BACKUP_ENCRYPTION:-none}"
BACKUP_KEEP_PLAINTEXT="${BACKUP_KEEP_PLAINTEXT:-0}"
mkdir -p "${BACKUP_DIR}"
LOG_FILE="${LOG_FILE:-${BACKUP_DIR}/backup.log}"
trap on_err ERR

require_cmd pg_dump
require_cmd pg_restore
require_cmd sha256sum

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BASE="${BACKUP_DIR%/}/xiangmu-${STAMP}-$$"
DUMP="${BASE}.dump"
PARTIAL="${DUMP}.partial"
START_MS="$(now_ms)"
PG_URL="$(normalize_pg_url "${DATABASE_URL}")"

cleanup_partial() {
  rm -f "${PARTIAL}"
}
trap cleanup_partial EXIT

log INFO "starting backup dir=${BACKUP_DIR} stamp=${STAMP}"
log INFO "checking connectivity"
wait_for_pg "${PG_URL}" 10 || die "database is not reachable"
ROLE_ATTR="$(psql_scalar "${PG_URL}" "SELECT current_user || ' bypassrls=' || rolbypassrls FROM pg_roles WHERE rolname = current_user")"
log INFO "connected as ${ROLE_ATTR}"

log INFO "pg_dump --format=custom --compress=${BACKUP_COMPRESSION_LEVEL}"
pg_dump "${PG_URL}" \
  --format=custom \
  --compress="${BACKUP_COMPRESSION_LEVEL}" \
  --no-password \
  --file="${PARTIAL}"

DURATION_DUMP_MS=$(( $(now_ms) - START_MS ))
mv "${PARTIAL}" "${DUMP}"
trap - EXIT
trap on_err ERR

log INFO "verifying archive with pg_restore --list"
LIST_FILE="${BASE}.list.txt"
pg_restore --list "${DUMP}" >"${LIST_FILE}"
TABLE_COUNT="$(grep -cE ' TABLE DATA ' "${LIST_FILE}" || true)"
RELATION_COUNT="$(grep -cE ' TABLE ' "${LIST_FILE}" || true)"
[ "${TABLE_COUNT}" -gt 0 ] || log WARN "archive contains no TABLE DATA entries (empty database?)"
log INFO "archive verified: table_data=${TABLE_COUNT} relations=${RELATION_COUNT}"

log INFO "computing sha256"
(cd "${BACKUP_DIR}" && sha256sum "$(basename "${DUMP}")" >"$(basename "${DUMP}").sha256")
SHA256="$(cut -d' ' -f1 "${DUMP}.sha256")"

ARTIFACT="${DUMP}"
ENCRYPTED=false
if [ "${BACKUP_ENCRYPTION}" = "age" ]; then
  require_cmd age
  [ -n "${AGE_RECIPIENT:-}" ] || die "AGE_RECIPIENT is required when BACKUP_ENCRYPTION=age"
  log INFO "encrypting with age recipient=${AGE_RECIPIENT}"
  ARTIFACT="${DUMP}.age"
  age --encrypt --recipient "${AGE_RECIPIENT}" --output "${ARTIFACT}" "${DUMP}"
  (cd "${BACKUP_DIR}" && sha256sum "$(basename "${ARTIFACT}")" >"$(basename "${ARTIFACT}").sha256")
  SHA256="$(cut -d' ' -f1 "${ARTIFACT}.sha256")"
  ENCRYPTED=true
  if [ "${BACKUP_KEEP_PLAINTEXT}" != "1" ]; then
    rm -f "${DUMP}" "${DUMP}.sha256"
    log INFO "removed plaintext dump after encryption"
  fi
elif [ "${BACKUP_ENCRYPTION}" != "none" ]; then
  die "unsupported BACKUP_ENCRYPTION=${BACKUP_ENCRYPTION} (use none|age)"
fi

BYTES="$(wc -c <"${ARTIFACT}" | tr -d ' ')"
TOTAL_MS=$(( $(now_ms) - START_MS ))
MANIFEST="${ARTIFACT}.json"
cat >"${MANIFEST}" <<JSON
{
  "service": "xiangmu",
  "kind": "postgres-logical-backup",
  "created_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "artifact": "$(json_escape "${ARTIFACT}")",
  "format": "pg_dump-custom",
  "encrypted": ${ENCRYPTED},
  "compression_level": ${BACKUP_COMPRESSION_LEVEL},
  "sha256": "${SHA256}",
  "bytes": ${BYTES},
  "table_data_entries": ${TABLE_COUNT},
  "relations": ${RELATION_COUNT},
  "dump_duration_ms": ${DURATION_DUMP_MS},
  "total_duration_ms": ${TOTAL_MS}
}
JSON

if [ "${BACKUP_RETENTION_DAYS}" -gt 0 ] 2>/dev/null; then
  log INFO "pruning artifacts older than ${BACKUP_RETENTION_DAYS} days"
  find "${BACKUP_DIR}" -maxdepth 1 -type f \
    \( -name 'xiangmu-*.dump' -o -name 'xiangmu-*.dump.age' \
       -o -name 'xiangmu-*.dump.sha256' -o -name 'xiangmu-*.dump.age.sha256' \
       -o -name 'xiangmu-*.list.txt' -o -name 'xiangmu-*.dump.json' \) \
    -mtime +"${BACKUP_RETENTION_DAYS}" -print -delete | while read -r old; do
      log INFO "pruned ${old}"
    done
fi

log INFO "backup complete file=${ARTIFACT} sha256=${SHA256} bytes=${BYTES} total_ms=${TOTAL_MS}"
printf 'BACKUP_FILE=%s\n' "${ARTIFACT}"
printf 'BACKUP_SHA256=%s\n' "${SHA256}"
printf 'BACKUP_MANIFEST=%s\n' "${MANIFEST}"
printf 'BACKUP_TOTAL_MS=%s\n' "${TOTAL_MS}"
