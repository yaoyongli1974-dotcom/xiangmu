#!/usr/bin/env bash
# Verify a backup artifact without restoring it:
#   1. checksum matches the .sha256 sidecar (of the stored artifact)
#   2. pg_restore --list succeeds (archive readable)
#   3. table-data entries can be counted
# If the artifact is age-encrypted, AGE_IDENTITY_FILE is required for step 2.
#
# Usage: verify_backup.sh /path/to/xiangmu-*.dump[.age]
# Env: AGE_IDENTITY_FILE (age private key file)
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib/common.sh
source "${SCRIPT_DIR}/../lib/common.sh"

[ "$#" -eq 1 ] || die "usage: $0 <backup-file>"
ARTIFACT="$1"
[ -f "${ARTIFACT}" ] || die "backup file not found: ${ARTIFACT}"
LOG_FILE="${LOG_FILE:-$(dirname "${ARTIFACT}")/backup-verify.log}"
trap on_err ERR
require_cmd pg_restore
require_cmd sha256sum

START_MS="$(now_ms)"
CHECKSUM_OK=false
if [ -f "${ARTIFACT}.sha256" ]; then
  log INFO "verifying sha256 sidecar"
  (cd "$(dirname "${ARTIFACT}")" && sha256sum --check "$(basename "${ARTIFACT}.sha256")")
  CHECKSUM_OK=true
else
  log WARN "no .sha256 sidecar for ${ARTIFACT}"
fi

ARCHIVE="${ARTIFACT}"
DECRYPTED=""
cleanup() {
  if [ -n "${DECRYPTED}" ]; then rm -f "${DECRYPTED}"; fi
}
trap cleanup EXIT

if [[ "${ARTIFACT}" == *.age ]]; then
  require_cmd age
  [ -n "${AGE_IDENTITY_FILE:-}" ] || die "AGE_IDENTITY_FILE is required to inspect an encrypted backup"
  DECRYPTED="$(mktemp "${TMPDIR:-/tmp}/xm-verify-XXXXXX.dump")"
  log INFO "decrypting archive for inspection"
  age --decrypt --identity "${AGE_IDENTITY_FILE}" --output "${DECRYPTED}" "${ARTIFACT}"
  ARCHIVE="${DECRYPTED}"
fi

log INFO "listing archive contents"
LIST_OUT="$(mktemp "${TMPDIR:-/tmp}/xm-list-XXXXXX.txt")"
trap 'rm -f "${LIST_OUT}" ${DECRYPTED:+"${DECRYPTED}"}' EXIT
pg_restore --list "${ARCHIVE}" >"${LIST_OUT}"

TABLE_DATA="$(grep -cE ' TABLE DATA ' "${LIST_OUT}" || true)"
RELATIONS="$(grep -cE ' TABLE ' "${LIST_OUT}" || true)"
SCHEMAS="$(grep -cE ' SCHEMA ' "${LIST_OUT}" || true)"
[ "${TABLE_DATA}" -gt 0 ] && DATA_STATUS="ok" || DATA_STATUS="warn-no-table-data"

TOTAL_MS=$(( $(now_ms) - START_MS ))
log INFO "verification: checksum_ok=${CHECKSUM_OK} table_data=${TABLE_DATA} relations=${RELATIONS} schemas=${SCHEMAS} total_ms=${TOTAL_MS}"
if [ "${CHECKSUM_OK}" = true ]; then
  log INFO "BACKUP VERIFIED: ${ARTIFACT}"
else
  log WARN "backup archive readable but unchecksummed: ${ARTIFACT}"
fi

printf 'VERIFY_FILE=%s\n' "${ARTIFACT}"
printf 'VERIFY_CHECKSUM_OK=%s\n' "${CHECKSUM_OK}"
printf 'VERIFY_TABLE_DATA=%s\n' "${TABLE_DATA}"
printf 'VERIFY_RELATIONS=%s\n' "${RELATIONS}"
printf 'VERIFY_STATUS=%s\n' "${DATA_STATUS}"
printf 'VERIFY_TOTAL_MS=%s\n' "${TOTAL_MS}"
