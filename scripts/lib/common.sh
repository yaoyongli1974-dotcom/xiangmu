#!/usr/bin/env bash
# Shared helpers for ops scripts. Source, do not execute.
# shellcheck shell=bash

set -o pipefail

log() {
  local level="$1"
  shift
  local line
  line="$(date -u +%Y-%m-%dT%H:%M:%SZ) [${level}] $*"
  printf '%s\n' "$line" >&2
  if [ -n "${LOG_FILE:-}" ]; then
    printf '%s\n' "$line" >>"${LOG_FILE}"
  fi
}

die() {
  log ERROR "$*"
  exit 1
}

on_err() {
  local exit_code=$?
  log ERROR "command failed (exit ${exit_code}) at line ${BASH_LINENO[0]}: ${BASH_COMMAND}"
  exit "${exit_code}"
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "required command not found: $1"
}

now_ms() {
  if date +%s%3N >/dev/null 2>&1; then
    date +%s%3N
  else
    python3 -c 'import time; print(int(time.time()*1000))'
  fi
}

json_escape() {
  printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' -e ':a;N;$!ba;s/\n/\\n/g'
}

# Mask the password component of a connection URL before logging/reporting.
redact_url() {
  printf '%s' "$1" | sed -E 's#(://[^:/@]+:)[^@]*@#\1***@#'
}

# Convert SQLAlchemy driver URLs (postgresql+psycopg://) to libpq URLs.
normalize_pg_url() {
  local url="$1"
  url="${url/postgresql+psycopg:\/\//postgresql://}"
  url="${url/postgresql+asyncpg:\/\//postgresql://}"
  url="${url/postgresql+psycopg2:\/\//postgresql://}"
  printf '%s' "$url"
}

# Replace the database name in a libpq URL. Requires python3.
url_with_db() {
  local url="$1" db="$2"
  python3 - "$url" "$db" <<'PY'
import sys
import urllib.parse as up

url, db = sys.argv[1], sys.argv[2]
parts = up.urlsplit(url)
print(up.urlunsplit((parts.scheme, parts.netloc, "/" + db, parts.query, parts.fragment)))
PY
}

psql_url() {
  psql "$(normalize_pg_url "$1")" -X -q -v ON_ERROR_STOP=1 "${@:2}"
}

psql_scalar() {
  local url="$1" sql="$2"
  psql "$(normalize_pg_url "$url")" -X -q -A -t -v ON_ERROR_STOP=1 -c "$sql"
}

wait_for_pg() {
  local url="$1" attempts="${2:-60}"
  local i
  for ((i = 1; i <= attempts; i++)); do
    if pg_isready -d "$(normalize_pg_url "$url")" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  return 1
}

validate_db_name() {
  local name="$1"
  [[ "$name" =~ ^[a-z][a-z0-9_]{0,62}$ ]] || die "invalid database name: '$name' (use ^[a-z][a-z0-9_]{0,62}$)"
  case "$name" in
    postgres | template0 | template1) die "refusing to use reserved database name: $name" ;;
  esac
}

# Number of non-system relations in a database (target URL).
public_table_count() {
  psql_scalar "$1" "
    SELECT count(*)
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public'
      AND c.relkind IN ('r', 'p')
      AND c.relname <> 'alembic_version';"
}

# Echo "enabled forced policies" for the public schema.
rls_counts() {
  psql_scalar "$1" "
    SELECT
      count(*) FILTER (WHERE c.relrowsecurity) || ' ' ||
      count(*) FILTER (WHERE c.relforcerowsecurity) || ' ' ||
      (SELECT count(*) FROM pg_policies WHERE schemaname = 'public')
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p');"
}
