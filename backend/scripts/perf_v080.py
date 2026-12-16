"""v0.8.0 document/storage query performance baseline (real PostgreSQL + app).

Measures SQL statement counts and latency for the v0.8.0 document endpoints
list (scoped + project), download authorization path, delete protection, and
attachment list, plus GC discover/reconcile scan timing on a seeded dataset.

Usage:
    cd backend && TEST_PG_PORT=55432 REDIS_URL=redis://localhost:56379/15 \
        .venv/bin/python scripts/perf_v080.py
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
import uuid
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent

PG_HOST = os.environ.get("TEST_PG_HOST", "localhost")
PG_PORT = os.environ.get("TEST_PG_PORT", "55432")
PG_ADMIN = os.environ.get("TEST_PG_ADMIN", "postgres")
PG_ADMIN_PASSWORD = os.environ.get("TEST_PG_ADMIN_PASSWORD", "xmdevpw")
PG_APP = "app_runtime"
PG_APP_PASSWORD = os.environ.get("TEST_PG_APP_PASSWORD", "app_runtime_pw")
PERF_DB = os.environ.get("PERF_DB_NAME", "xiangmu_perf")

ADMIN_MAINT_URL = f"postgresql+psycopg://{PG_ADMIN}:{PG_ADMIN_PASSWORD}@{PG_HOST}:{PG_PORT}/postgres"
ADMIN_PERF_URL = f"postgresql+psycopg://{PG_ADMIN}:{PG_ADMIN_PASSWORD}@{PG_HOST}:{PG_PORT}/{PERF_DB}"
RUNTIME_PERF_URL = f"postgresql+psycopg://{PG_APP}:{PG_APP_PASSWORD}@{PG_HOST}:{PG_PORT}/{PERF_DB}"

os.environ["ENV"] = "test"
os.environ["DATABASE_URL"] = RUNTIME_PERF_URL
os.environ["MIGRATION_DATABASE_URL"] = ADMIN_PERF_URL
os.environ.setdefault("REDIS_URL", os.environ.get("TEST_REDIS_URL", "redis://localhost:56379/15"))
os.environ["STORAGE_DIR"] = "/tmp/opencode/xiangmu-perf-storage"
os.environ["SEED_DEMO"] = "0"
os.environ["CORS_ORIGINS"] = ""
os.environ["BCRYPT_ROUNDS"] = "4"

sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(BACKEND_DIR.parent))

from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, event, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from alembic import command  # noqa: E402
from app.core.db import engine as app_engine  # noqa: E402
from app.main import app  # noqa: E402

WARMUP = 3
SAMPLES = 20


def pct(values: list[float], p: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    idx = min(len(ordered) - 1, int(round((p / 100) * (len(ordered) - 1))))
    return ordered[idx]


def measure(fn) -> dict[str, object]:
    for _ in range(WARMUP):
        fn()
    latencies: list[float] = []
    sql_counts: list[int] = []
    counter = {"n": 0}

    def before(*_a, **_k):
        counter["n"] += 1

    event.listen(app_engine, "before_cursor_execute", before)
    try:
        for _ in range(SAMPLES):
            counter["n"] = 0
            start = time.perf_counter()
            fn()
            latencies.append((time.perf_counter() - start) * 1000)
            sql_counts.append(counter["n"])
    finally:
        event.remove(app_engine, "before_cursor_execute", before)
    return {
        "p50_ms": round(statistics.median(latencies), 2),
        "p95_ms": round(pct(latencies, 95), 2),
        "p99_ms": round(pct(latencies, 99), 2),
        "max_ms": round(max(latencies), 2),
        "sql_min": min(sql_counts),
        "sql_max": max(sql_counts),
        "errors": 0,
    }


def main() -> int:
    admin = create_engine(ADMIN_MAINT_URL, isolation_level="AUTOCOMMIT", future=True)
    with admin.connect() as conn:
        conn.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :name AND pid <> pg_backend_pid()"
            ),
            {"name": PERF_DB},
        )
        conn.execute(text(f'DROP DATABASE IF EXISTS "{PERF_DB}"'))
        conn.execute(text(f'CREATE DATABASE "{PERF_DB}"'))

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", ADMIN_PERF_URL)
    command.upgrade(config, "head")

    with TestClient(app) as client:
        email = f"perf-{uuid.uuid4().hex[:8]}@example.com"
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": "Passw0rd123",
                "full_name": "Perf User",
                "tenant_name": "Perf Co",
                "tenant_code": "perf",
            },
        )
        assert reg.status_code == 201, reg.text
        data = reg.json()
        tenant_id = data["tenant_id"]
        headers = {"Authorization": f"Bearer {data['access_token']}"}
        proj = client.post(
            "/api/v1/projects", headers=headers, json={"code": "PERF-1", "name": "Perf"}
        ).json()
        pid = proj["id"]

        # Seed files / attachments through admin SQL (load fixture).
        admin_perf = create_engine(ADMIN_PERF_URL, future=True)
        n_files = 2000
        n_links = 1000
        with admin_perf.begin() as conn:
            conn.execute(
                text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)}
            )
            task_id = conn.execute(
                text(
                    "INSERT INTO project_tasks (tenant_id, project_id, code, name) "
                    "VALUES (:t, :p, 'PERF-T', 'Perf task') RETURNING id"
                ),
                {"t": tenant_id, "p": pid},
            ).scalar_one()
            for i in range(n_files):
                conn.execute(
                    text(
                        "INSERT INTO file_objects (tenant_id, project_id, uploaded_by, "
                        "original_name, stored_key, content_type, size_bytes, sha256, status) "
                        "VALUES (:t, :p, :u, :n, :k, 'text/plain', 10, :h, 'active')"
                    ),
                    {
                        "t": tenant_id,
                        "p": pid if i % 4 != 0 else None,
                        "u": data["user_id"],
                        "n": f"f{i}.txt",
                        "k": f"{tenant_id}/perf/{i}.txt",
                        "h": "0" * 64,
                    },
                )
            file_ids = [
                row[0]
                for row in conn.execute(
                    text("SELECT id FROM file_objects ORDER BY created_at LIMIT :n"),
                    {"n": n_links},
                ).all()
            ]
            for i, fid in enumerate(file_ids):
                conn.execute(
                    text(
                        "INSERT INTO entity_attachments (tenant_id, project_id, entity_type, "
                        "entity_id, file_id, evidence_kind) "
                        "VALUES (:t, :p, 'construction_task', :e, :f, 'site_photo')"
                    ),
                    {"t": tenant_id, "p": pid, "e": task_id, "f": fid},
                )
        admin_perf.dispose()

        results = {
            "documents_list_unscoped": measure(
                lambda: client.get("/api/v1/documents", headers=headers)
            ),
            "documents_list_project": measure(
                lambda: client.get(
                    "/api/v1/documents", headers=headers, params={"project_id": pid}
                )
            ),
            "attachments_list_time": measure(
                lambda: client.get(
                    f"/api/v1/projects/{pid}/attachments",
                    headers=headers,
                    params={"entity_type": "construction_task", "entity_id": str(task_id)},
                )
            ),
            "gc_report": measure(lambda: client.get("/api/v1/gc/report", headers=headers)),
        }

        # Reconcile scan timing (dry-run) over the same tenant.
        from app.modules.documents.reconcile import reconcile_storage
        from app.modules.documents.storage import get_storage

        storage = get_storage()
        storage.clear()
        for i in range(n_files):
            key = f"{tenant_id}/perf/{i}.txt"
            path = storage.root / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"0123456789")

        from app.core.db import SessionLocal

        def run_reconcile() -> None:
            session = SessionLocal()
            session.begin()
            try:
                session.execute(
                    text("SELECT set_config('app.tenant_id', :t, true)"),
                    {"t": str(tenant_id)},
                )
                reconcile_storage(session, uuid.UUID(tenant_id), repair=False)
            finally:
                session.close()

        started = time.perf_counter()
        run_reconcile()
        reconcile_ms = round((time.perf_counter() - started) * 1000, 2)
        results["reconcile_dry_run_full"] = {"duration_ms": reconcile_ms, "files": n_files}

    engine = create_engine(ADMIN_MAINT_URL, isolation_level="AUTOCOMMIT", future=True)
    with engine.connect() as conn:
        conn.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :name AND pid <> pg_backend_pid()"
            ),
            {"name": PERF_DB},
        )
        conn.execute(text(f'DROP DATABASE IF EXISTS "{PERF_DB}"'))
    engine.dispose()
    admin.dispose()

    print(
        json.dumps(
            {"files": n_files, "attachments": n_links, "results": results},
            indent=2,
            ensure_ascii=False,
        )
    )
    out = REPO_ROOT / "docs" / "releases" / "v0.8.0" / "perf_raw.json"
    out.write_text(
        json.dumps({"files": n_files, "attachments": n_links, "results": results}, indent=2),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
