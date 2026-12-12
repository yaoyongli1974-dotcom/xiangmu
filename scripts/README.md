# Ops scripts

All scripts are Bash 5 + PostgreSQL 17 client + Docker. They log human output
to stderr (and a log file) and keep stdout machine-readable (`KEY=value` or
JSON) where noted. Nothing here contains production secrets.

| Script | Purpose |
| --- | --- |
| `backup/backup.sh` | `pg_dump -Fc`, sha256 sidecar, optional age encryption, `pg_restore --list` verification, retention, JSON manifest. Requires a role that can read FORCE RLS tables (`backup_operator` / superuser). |
| `backup/verify_backup.sh` | Checksum + archive listing + table-data count of an existing artifact. |
| `restore/restore.sh` | Restore into a new database; refuses non-empty targets unless `--force`; creates owner, restores, runs `verify_restore.sh`. |
| `restore/verify_restore.sh` | Acceptance SQL: alembic version, table count, RLS enabled/forced, policy count, cross-tenant probe. Exits non-zero on mismatch. |
| `dr_drill.sh` | Self-contained Docker drill: ephemeral PG 17, two tenants, backup, outage, restore to `dr_restore`, version/data/RLS/cross-tenant checks, timings, JSON summary. |
| `check_version_consistency.sh` | `VERSION` == backend pyproject == frontend package.json == git tag. |
| `healthcheck.sh` | Asserts `/healthz` and `/readyz` JSON `status` fields. |
| `lib/common.sh` | Shared logging, URL normalization, psql helpers. |

## Backup

```bash
export DATABASE_URL='postgresql://backup_operator:***@host:5432/xiangmu'
BACKUP_DIR=./backups ./scripts/backup/backup.sh
```

Encryption (optional):

```bash
BACKUP_ENCRYPTION=age AGE_RECIPIENT='age1...' ./scripts/backup/backup.sh
AGE_IDENTITY_FILE=./age.key ./scripts/backup/verify_backup.sh backups/xiangmu-*.dump.age
```

`-Fc` is already compressed; gzip is intentionally not applied. Restore accepts
`.dump` and `.dump.age`.

## Restore

```bash
RESTORE_ADMIN_URL='postgresql://postgres:***@host:5432/postgres' \
APP_RUNTIME_URL='postgresql://app_runtime:***@host:5432/dr_restore' \
  ./scripts/restore/restore.sh dr_restore --from backups/xiangmu-....dump
```

The admin connection must be a superuser: restore recreates owners, grants and
RLS policies. The runtime URL is optional; without it the isolation probe uses
`SET ROLE app_runtime` on the admin connection. Restore refuses a non-empty
target unless `--force`. The RLS `ENABLE/FORCE` statements are in the dump's
post-data section, so table data is copied before RLS is active.

## Drill

```bash
./scripts/dr_drill.sh          # ephemeral container, removed afterwards
./scripts/dr_drill.sh --keep   # keep container + workdir for inspection
```

Writes `artifacts/dr_drill-<stamp>.log`, `.json`, `-verify.json`. Real Alembic
migrations are used when `backend/alembic.ini` and version files exist;
otherwise the log states `migration_mode=minimal-schema` and a representative
tenant/RLS table is created. The summary reports what actually happened.

## Compose

```bash
cp .env.example .env   # replace placeholders
docker compose up -d --build
./scripts/healthcheck.sh --base http://localhost:8080
```

`/readyz` returns `{"status":"ready"}` in v0.1.0; override with
`--expect-ready` if the app reports a different contract.

Optional daily backups: `docker compose --profile ops up -d backup`.
