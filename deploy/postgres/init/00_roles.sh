#!/usr/bin/env bash
# First-boot role provisioning for the postgres docker image.
# Runs only when the data volume is empty. Passwords arrive via environment
# from compose; no secret is written to the image.
set -Eeuo pipefail

: "${MIGRATION_OWNER_PASSWORD:?MIGRATION_OWNER_PASSWORD must be set}"
: "${APP_RUNTIME_PASSWORD:?APP_RUNTIME_PASSWORD must be set}"
: "${BACKUP_OPERATOR_PASSWORD:?BACKUP_OPERATOR_PASSWORD must be set}"
: "${RESTORE_OPERATOR_PASSWORD:?RESTORE_OPERATOR_PASSWORD must be set}"

psql -v ON_ERROR_STOP=1 \
     --username "${POSTGRES_USER}" \
     --dbname "${POSTGRES_DB}" \
     -v dbname="${POSTGRES_DB}" \
     -v migration_pw="${MIGRATION_OWNER_PASSWORD}" \
     -v runtime_pw="${APP_RUNTIME_PASSWORD}" \
     -v backup_pw="${BACKUP_OPERATOR_PASSWORD}" \
     -v restore_pw="${RESTORE_OPERATOR_PASSWORD}" <<'EOSQL'
-- Owners run DDL (Alembic) but must not bypass RLS.
SELECT format(
  'CREATE ROLE migration_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD %L',
  :'migration_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'migration_owner')\gexec
ALTER ROLE migration_owner PASSWORD :'migration_pw';

-- Runtime role: DML only, never bypasses RLS.
SELECT format(
  'CREATE ROLE app_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD %L',
  :'runtime_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_runtime')\gexec
ALTER ROLE app_runtime PASSWORD :'runtime_pw';

-- Backup role: BYPASSRLS is mandatory to dump FORCE RLS tables.
SELECT format(
  'CREATE ROLE backup_operator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE BYPASSRLS PASSWORD %L',
  :'backup_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'backup_operator')\gexec
ALTER ROLE backup_operator PASSWORD :'backup_pw';

-- Restore role: may create the target database but does not touch prod writes.
SELECT format(
  'CREATE ROLE restore_operator LOGIN NOSUPERUSER CREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD %L',
  :'restore_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'restore_operator')\gexec
ALTER ROLE restore_operator PASSWORD :'restore_pw';

GRANT CONNECT ON DATABASE :"dbname" TO migration_owner, app_runtime, backup_operator, restore_operator;
-- Trusted extensions (citext) require CREATE on the database, not superuser.
GRANT CREATE ON DATABASE :"dbname" TO migration_owner;

-- migration_owner owns application DDL in public.
ALTER SCHEMA public OWNER TO migration_owner;
GRANT USAGE, CREATE ON SCHEMA public TO migration_owner;
GRANT USAGE ON SCHEMA public TO app_runtime, backup_operator, restore_operator;

-- Backup reads every application table regardless of RLS; pg_dump also reads
-- sequence state, so sequence privileges are required.
GRANT SELECT ON ALL TABLES IN SCHEMA public TO backup_operator;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO backup_operator;
ALTER DEFAULT PRIVILEGES FOR ROLE migration_owner IN SCHEMA public
  GRANT SELECT ON TABLES TO backup_operator;
ALTER DEFAULT PRIVILEGES FOR ROLE migration_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO backup_operator;
GRANT USAGE ON SCHEMA public TO backup_operator;
EOSQL

echo "roles provisioned: migration_owner app_runtime backup_operator restore_operator"
