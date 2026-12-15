"""v0.7.0 performance baseline against a real PostgreSQL instance.

Creates a throwaway database, migrates it to head, seeds a reproducible data
set through raw SQL (bypassing RLS on purpose — this is a *load* fixture, the
isolation guarantees are covered by the RLS test suite), then measures the
read paths that the professional delivery loop and the v0.7.0 master data
(equipment models / location tree) depend on.

Usage:
    cd backend && TEST_PG_PORT=55432 REDIS_URL=redis://localhost:56379/15 \
        .venv/bin/python scripts/perf_v070.py

Output: markdown table on stdout + docs/releases/v0.7.0/perf_raw.json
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

ADMIN_MAINT_URL = (
    f"postgresql+psycopg://{PG_ADMIN}:{PG_ADMIN_PASSWORD}@{PG_HOST}:{PG_PORT}/postgres"
)
ADMIN_PERF_URL = (
    f"postgresql+psycopg://{PG_ADMIN}:{PG_ADMIN_PASSWORD}@{PG_HOST}:{PG_PORT}/{PERF_DB}"
)
RUNTIME_PERF_URL = (
    f"postgresql+psycopg://{PG_APP}:{PG_APP_PASSWORD}@{PG_HOST}:{PG_PORT}/{PERF_DB}"
)

# Must be set before importing the application (settings are cached at import).
os.environ["ENV"] = "test"
os.environ["DATABASE_URL"] = RUNTIME_PERF_URL
os.environ["MIGRATION_DATABASE_URL"] = ADMIN_PERF_URL
os.environ["BCRYPT_ROUNDS"] = "4"
os.environ["SEED_DEMO"] = "0"
os.environ["CORS_ORIGINS"] = ""
os.environ.setdefault(
    "REDIS_URL", os.environ.get("TEST_REDIS_URL", "redis://localhost:56379/15")
)
os.environ["STORAGE_DIR"] = str(
    Path(os.environ.get("TMPDIR", "/tmp")) / "opencode" / "xiangmu-perf-storage"
)

sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import create_engine, event, text  # noqa: E402

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402

# --- reproducible data set ---------------------------------------------------

SCALE = {
    "systems": 12,
    "points": 1000,
    "equipment": 600,
    "bindings": 600,
    "project_tasks": 200,
    "wbs_nodes": 50,
    "quantity_items": 50,
    "construction_records": 400,
    "commissioning_tasks": 400,
    "commissioning_items": 900,
    "project_issues": 300,
    "acceptances": 150,
    # v0.7.0 master data
    "equipment_models": 200,
    "locations": 150,
}

ITERATIONS = int(os.environ.get("PERF_ITERATIONS", "30"))
WARMUP = 3


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round(pct / 100 * (len(ordered) - 1)))))
    return ordered[idx]


def reset_database() -> None:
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
    admin.dispose()


def migrate() -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", ADMIN_PERF_URL)
    command.upgrade(config, "head")


def seed(admin_url: str, tenant_id, project_id, user_id) -> None:
    """Bulk rows via SQL: fast, reproducible, RLS-agnostic (admin connection)."""
    engine = create_engine(admin_url, future=True)
    rng = "md5(random()::text)"  # deterministic-ish unique suffix per row
    with engine.begin() as conn:
        # engineering systems
        conn.execute(
            text(
                "INSERT INTO engineering_systems "
                "(tenant_id, project_id, code, name, path, sort_no, status) "
                "SELECT :t, :p, 'SYS-' || i, '系统 ' || i, 'SYS-' || i, i, 'active' "
                "FROM generate_series(1, :n) i"
            ),
            {"t": tenant_id, "p": project_id, "n": SCALE["systems"]},
        )
        # points
        conn.execute(
            text(
                "INSERT INTO location_points (tenant_id, project_id, code, name, floor, room) "
                "SELECT :t, :p, 'PT-' || lpad(i::text, 5, '0'), '点位 ' || i, "
                "'F' || (i % 20), 'R' || (i % 300) "
                "FROM generate_series(1, :n) i"
            ),
            {"t": tenant_id, "p": project_id, "n": SCALE["points"]},
        )
        # equipment
        conn.execute(
            text(
                "INSERT INTO equipment (tenant_id, project_id, code, name, model, status) "
                "SELECT :t, :p, 'EQ-' || lpad(i::text, 5, '0'), '设备 ' || i, "
                "'M-' || mod(i, 40), CASE WHEN mod(i, 3) = 0 THEN 'installed' ELSE 'planned' END "
                "FROM generate_series(1, :n) i"
            ),
            {"t": tenant_id, "p": project_id, "n": SCALE["equipment"]},
        )
        # bindings: first N points <-> first N equipment
        conn.execute(
            text(
                "INSERT INTO equipment_point_bindings "
                "(tenant_id, project_id, equipment_id, point_id, quantity) "
                "SELECT :t, :p, e.id, p.id, 1 "
                "FROM (SELECT id, row_number() OVER (ORDER BY code) rn "
                "      FROM equipment WHERE project_id = :p) e "
                "JOIN (SELECT id, row_number() OVER (ORDER BY code) rn "
                "      FROM location_points WHERE project_id = :p) p ON p.rn = e.rn "
                "WHERE e.rn <= :n"
            ),
            {"t": tenant_id, "p": project_id, "n": SCALE["bindings"]},
        )
        # WBS nodes
        conn.execute(
            text(
                "INSERT INTO wbs_nodes (tenant_id, project_id, code, name, node_type) "
                "SELECT :t, :p, 'W-' || i, 'WBS ' || i, 'work_package' "
                "FROM generate_series(1, :n) i"
            ),
            {"t": tenant_id, "p": project_id, "n": SCALE["wbs_nodes"]},
        )
        # quantities
        conn.execute(
            text(
                "INSERT INTO quantity_items "
                "(tenant_id, project_id, code, name, unit, planned_quantity, "
                " approved_quantity, status) "
                "SELECT :t, :p, 'Q-' || i, '工程量 ' || i, 'm', 100, 100, 'approved' "
                "FROM generate_series(1, :n) i"
            ),
            {"t": tenant_id, "p": project_id, "n": SCALE["quantity_items"]},
        )
        # construction tasks
        conn.execute(
            text(
                "INSERT INTO project_tasks "
                "(tenant_id, project_id, code, name, status, progress) "
                "SELECT :t, :p, 'T-' || lpad(i::text, 5, '0'), '任务 ' || i, "
                "CASE WHEN mod(i, 4) = 0 THEN 'completed' ELSE 'todo' END, "
                "CASE WHEN mod(i, 4) = 0 THEN 100 ELSE 0 END "
                "FROM generate_series(1, :n) i"
            ),
            {"t": tenant_id, "p": project_id, "n": SCALE["project_tasks"]},
        )
        # construction records
        conn.execute(
            text(
                "INSERT INTO construction_records "
                "(tenant_id, project_id, record_code, content, status, record_date, "
                " submitted_at, reviewed_at, reviewed_by_user_id) "
                "SELECT :t, :p, 'CR-' || lpad(i::text, 5, '0'), '施工记录 ' || i, "
                " CASE WHEN mod(i, 3) = 0 THEN 'confirmed' "
                "      WHEN mod(i, 3) = 1 THEN 'submitted' ELSE 'draft' END, "
                " date '2026-12-01' + mod(i, 30), "
                " CASE WHEN mod(i, 3) <> 2 THEN now() ELSE NULL END, "
                " CASE WHEN mod(i, 3) = 0 THEN now() ELSE NULL END, "
                " CASE WHEN mod(i, 3) = 0 THEN :u ELSE NULL END "
                "FROM generate_series(1, :n) i"
            ),
            {
                "t": tenant_id,
                "p": project_id,
                "n": SCALE["construction_records"],
                "u": user_id,
            },
        )
        # issues
        conn.execute(
            text(
                "INSERT INTO project_issues "
                "(tenant_id, project_id, code, title, status, severity) "
                "SELECT :t, :p, 'QI-' || lpad(i::text, 5, '0'), '问题 ' || i, "
                "CASE WHEN mod(i, 3) = 0 THEN 'closed' ELSE 'open' END, 'medium' "
                "FROM generate_series(1, :n) i"
            ),
            {"t": tenant_id, "p": project_id, "n": SCALE["project_issues"]},
        )
        # commissioning tasks: half failed (linked to issues), half planned
        conn.execute(
            text(
                "INSERT INTO commissioning_tasks "
                "(tenant_id, project_id, task_code, name, system_id, point_id, "
                " status, result, issue_id, version) "
                "SELECT :t, :p, 'CT-' || lpad(i::text, 5, '0'), '调试 ' || i, "
                " s.id, pt.id, "
                " CASE WHEN mod(i, 2) = 0 THEN 'failed' ELSE 'planned' END, "
                " CASE WHEN mod(i, 2) = 0 THEN 'fail' ELSE NULL END, "
                " CASE WHEN mod(i, 2) = 0 THEN iss.id ELSE NULL END, 1 "
                "FROM generate_series(1, :n) i "
                "JOIN (SELECT id, row_number() OVER (ORDER BY code) rn "
                "      FROM engineering_systems WHERE project_id = :p) s "
                "  ON s.rn = mod(i - 1, :sys) + 1 "
                "JOIN (SELECT id, row_number() OVER (ORDER BY code) rn "
                "      FROM location_points WHERE project_id = :p) pt ON pt.rn = i "
                "LEFT JOIN (SELECT id, row_number() OVER (ORDER BY code) rn "
                "           FROM project_issues WHERE project_id = :p) iss "
                "  ON iss.rn = mod(i - 1, :issues) + 1 AND mod(i, 2) = 0"
            ),
            {
                "t": tenant_id,
                "p": project_id,
                "n": SCALE["commissioning_tasks"],
                "sys": SCALE["systems"],
                "issues": SCALE["project_issues"],
            },
        )
        # commissioning items: ~2.25 per task, mixed results
        conn.execute(
            text(
                "INSERT INTO commissioning_items "
                "(tenant_id, project_id, task_id, seq, name, required, result) "
                "SELECT :t, :p, ct.id, sub.seq, '检查项 ' || sub.seq, sub.seq <= 2, "
                " CASE WHEN ct.status = 'failed' AND sub.seq = 1 THEN 'fail' "
                "      WHEN sub.seq = 3 THEN 'not_applicable' ELSE 'pass' END "
                "FROM commissioning_tasks ct "
                "CROSS JOIN LATERAL (SELECT s AS seq "
                "                    FROM generate_series(1, 3) s "
                "                    WHERE s <= 1 + (mod(hashtext(ct.task_code), 3))) sub "
                "WHERE ct.project_id = :p"
            ),
            {"t": tenant_id, "p": project_id, "n": SCALE["commissioning_items"]},
        )
        # acceptances: mostly draft/submitted, some accepted
        conn.execute(
            text(
                "INSERT INTO acceptances "
                "(tenant_id, project_id, acceptance_code, name, point_id, status, "
                " version, submitted_at, decided_at, decided_by_user_id) "
                "SELECT :t, :p, 'AC-' || lpad(i::text, 5, '0'), '验收 ' || i, pt.id, "
                " CASE WHEN mod(i, 5) = 0 THEN 'accepted' "
                "      WHEN mod(i, 3) = 0 THEN 'submitted' ELSE 'draft' END, 1, "
                " CASE WHEN mod(i, 5) = 0 OR mod(i, 3) = 0 THEN now() ELSE NULL END, "
                " CASE WHEN mod(i, 5) = 0 THEN now() ELSE NULL END, "
                " CASE WHEN mod(i, 5) = 0 THEN :u ELSE NULL END "
                "FROM generate_series(1, :n) i "
                "JOIN (SELECT id, row_number() OVER (ORDER BY code) rn "
                "      FROM location_points WHERE project_id = :p) pt ON pt.rn = i"
            ),
            {
                "t": tenant_id,
                "p": project_id,
                "n": SCALE["acceptances"],
                "u": user_id,
            },
        )
        # v0.7.0 master data: equipment models (project-level catalog)
        conn.execute(
            text(
                "INSERT INTO equipment_models "
                "(tenant_id, project_id, id, code, name, manufacturer, model_code, "
                " category, spec, spec_version, status, creator_user_id, "
                " created_at, updated_at) "
                "SELECT :t, :p, gen_random_uuid(), 'MDL-' || lpad(g::text, 5, '0'), "
                "       '型号 ' || g, '厂商 ' || mod(g, 12), "
                "       'MC-' || lpad(g::text, 5, '0'), 'equipment', '规格 ' || g, "
                "       'V1.' || mod(g, 10), "
                "       CASE WHEN mod(g, 5) = 0 THEN 'archived' ELSE 'active' END, "
                "       :u, now(), now() "
                "FROM generate_series(1, :n) g"
            ),
            {"t": tenant_id, "p": project_id, "n": SCALE["equipment_models"], "u": user_id},
        )
        # v0.7.0 master data: 6 buildings -> 36 floors -> 108 rooms (150 nodes)
        conn.execute(
            text(
                "INSERT INTO locations "
                "(tenant_id, project_id, id, code, name, parent_id, location_type, "
                " path, sort_no, status, created_at, updated_at) "
                "SELECT :t, :p, gen_random_uuid(), 'BLD-' || lpad(g::text, 2, '0'), "
                "       '楼栋 ' || g, NULL, 'building', "
                "       'BLD-' || lpad(g::text, 2, '0'), g, 'active', now(), now() "
                "FROM generate_series(1, 6) g"
            ),
            {"t": tenant_id, "p": project_id},
        )
        conn.execute(
            text(
                "INSERT INTO locations "
                "(tenant_id, project_id, id, code, name, parent_id, location_type, "
                " path, sort_no, status, created_at, updated_at) "
                "SELECT :t, :p, gen_random_uuid(), 'FLR-' || lpad(g::text, 3, '0'), "
                "       '楼层 ' || g, "
                "       (SELECT l.id FROM locations l WHERE l.tenant_id = :t "
                "         AND l.project_id = :p "
                "         AND l.code = 'BLD-' || lpad(((g - 1) / 6 + 1)::text, 2, '0')), "
                "       'floor', "
                "       'BLD-' || lpad(((g - 1) / 6 + 1)::text, 2, '0') || '/FLR-' "
                "         || lpad(g::text, 3, '0'), "
                "       g, 'active', now(), now() "
                "FROM generate_series(1, 36) g"
            ),
            {"t": tenant_id, "p": project_id},
        )
        conn.execute(
            text(
                "INSERT INTO locations "
                "(tenant_id, project_id, id, code, name, parent_id, location_type, "
                " path, sort_no, status, created_at, updated_at) "
                "SELECT :t, :p, gen_random_uuid(), 'RM-' || lpad(g::text, 3, '0'), "
                "       '房间 ' || g, "
                "       (SELECT l.id FROM locations l WHERE l.tenant_id = :t "
                "         AND l.project_id = :p "
                "         AND l.code = 'FLR-' || lpad(((g - 1) / 3 + 1)::text, 3, '0')), "
                "       'room', "
                "       'BLD-' || lpad((((g - 1) / 3) / 6 + 1)::text, 2, '0') "
                "         || '/FLR-' || lpad(((g - 1) / 3 + 1)::text, 3, '0') "
                "         || '/RM-' || lpad(g::text, 3, '0'), "
                "       g, 'active', now(), now() "
                "FROM generate_series(1, 108) g"
            ),
            {"t": tenant_id, "p": project_id},
        )
        # link a reproducible subset of instances to the new master data
        conn.execute(
            text(
                "UPDATE equipment e SET model_id = ("
                "  SELECT m.id FROM equipment_models m"
                "  WHERE m.tenant_id = e.tenant_id AND m.project_id = e.project_id"
                "  ORDER BY m.code"
                "  LIMIT 1 OFFSET mod(abs(hashtext(e.code)), :n))"
            ),
            {"n": SCALE["equipment_models"]},
        )
        conn.execute(
            text(
                "UPDATE location_points p SET location_id = ("
                "  SELECT l.id FROM locations l"
                "  WHERE l.tenant_id = p.tenant_id AND l.project_id = p.project_id"
                "  ORDER BY l.path"
                "  LIMIT 1 OFFSET mod(abs(hashtext(p.code)), :n))"
            ),
            {"n": SCALE["locations"]},
        )
        # silence unused-var lint for the rng helper (kept for future determinism)
        del rng
    engine.dispose()


# --- query counting ----------------------------------------------------------

_query_counter = {"n": 0}


def _install_query_counter() -> None:
    # ``after_cursor_execute`` is a Connection/Engine level event; the session
    # factory is bound to the application engine, so listen on that engine.
    engine = getattr(SessionLocal, "bind", None) or SessionLocal.kw.get("bind")
    if engine is None:  # pragma: no cover - configuration guard
        raise RuntimeError("SessionLocal is not bound to an engine")

    def _count(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001
        _query_counter["n"] += 1

    event.listen(engine, "after_cursor_execute", _count)


def measure(client, method: str, url: str, headers: dict, label: str) -> dict:
    latencies: list[float] = []
    errors = 0
    for i in range(WARMUP + ITERATIONS):
        _query_counter["n"] = 0
        started = time.perf_counter()
        resp = client.request(method, url, headers=headers)
        elapsed = (time.perf_counter() - started) * 1000
        if resp.status_code >= 400:
            errors += 1
            if i == WARMUP:
                print(f"  !! {label} -> {resp.status_code}: {resp.text[:300]}")
        if i >= WARMUP:
            latencies.append(elapsed)
    return {
        "label": label,
        "endpoint": f"{method} {url}",
        "iterations": len(latencies),
        "errors": errors,
        "p50_ms": round(percentile(latencies, 50), 2),
        "p95_ms": round(percentile(latencies, 95), 2),
        "p99_ms": round(percentile(latencies, 99), 2),
        "mean_ms": round(statistics.fmean(latencies), 2) if latencies else 0.0,
        "max_ms": round(max(latencies), 2) if latencies else 0.0,
        "queries_per_request": _query_counter["n"],
    }


def main() -> int:
    print(f"[perf] resetting database {PERF_DB} ...")
    reset_database()
    print("[perf] migrating to head ...")
    migrate()

    _install_query_counter()

    with TestClient(app) as client:
        # register the owner (creates the user + membership + tenant roles)
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "email": "perf@example.com",
                "password": "Passw0rd123",
                "full_name": "Perf Owner",
                "tenant_name": "Perf 0.7.0",
                "tenant_code": "perf70",
            },
        )
        resp.raise_for_status()
        resp = client.post(
            "/api/v1/auth/login",
            json={
                "email": "perf@example.com",
                "password": "Passw0rd123",
                "tenant_code": "perf70",
            },
        )
        resp.raise_for_status()
        headers = {"Authorization": f"Bearer {resp.json()['access_token']}"}

        resp = client.post(
            "/api/v1/projects",
            headers=headers,
            json={"code": "PERF-01", "name": "性能基线项目"},
        )
        resp.raise_for_status()
        project_id = resp.json()["id"]

        # the seed needs the real tenant id of the registered tenant
        # admin connection: RLS hides tenants from the runtime role without a
        # bound tenant context, and this lookup happens outside any request.
        runtime = create_engine(ADMIN_PERF_URL, future=True)
        with runtime.connect() as conn:
            real_tenant = conn.execute(
                text(
                    "SELECT m.tenant_id FROM tenant_memberships m "
                    "JOIN users u ON u.id = m.user_id "
                    "WHERE u.email = 'perf@example.com' LIMIT 1"
                )
            ).scalar_one()
            user_id = conn.execute(
                text("SELECT id FROM users WHERE email = 'perf@example.com'")
            ).scalar_one()
        runtime.dispose()

        print(f"[perf] seeding {SCALE} ...")
        seed(ADMIN_PERF_URL, real_tenant, project_id, user_id)

        results = [
            measure(
                client, "GET",
                f"/api/v1/projects/{project_id}/points?page=1&page_size=50",
                headers, "点位列表 (50/页)",
            ),
            measure(
                client, "GET",
                f"/api/v1/projects/{project_id}/points?page=1&page_size=50&status=tested",
                headers, "点位列表-按状态过滤",
            ),
            measure(
                client, "GET",
                f"/api/v1/projects/{project_id}/equipment?page=1&page_size=50",
                headers, "设备列表 (50/页)",
            ),
            measure(
                client, "GET",
                f"/api/v1/projects/{project_id}/commissioning/tasks?page=1&page_size=50",
                headers, "调试任务列表 (50/页)",
            ),
            measure(
                client, "GET",
                f"/api/v1/projects/{project_id}/commissioning/tasks"
                "?page=1&page_size=50&status=failed",
                headers, "调试任务列表-失败过滤",
            ),
            measure(
                client, "GET",
                f"/api/v1/projects/{project_id}/issues/page?page=1&page_size=50",
                headers, "问题/整改列表 (50/页)",
            ),
            measure(
                client, "GET",
                f"/api/v1/projects/{project_id}/acceptances",
                headers, "验收列表",
            ),
            measure(
                client, "GET",
                f"/api/v1/projects/{project_id}/compliance",
                headers, "专业履约汇总",
            ),
            measure(
                client, "GET",
                f"/api/v1/projects/{project_id}/points?page=1&page_size=50&q=点位 9",
                headers, "点位搜索 (LIKE)",
            ),
            measure(
                client, "GET",
                f"/api/v1/projects/{project_id}/equipment-models"
                "?page=1&page_size=50",
                headers, "设备型号列表 (50/页)",
            ),
            measure(
                client, "GET",
                f"/api/v1/projects/{project_id}/equipment-models"
                "?page=1&page_size=50&q=型号 1",
                headers, "设备型号搜索 (LIKE)",
            ),
            measure(
                client, "GET",
                f"/api/v1/projects/{project_id}/locations?page=1&page_size=50",
                headers, "位置层级列表 (path 排序)",
            ),
            measure(
                client, "GET",
                f"/api/v1/projects/{project_id}/locations"
                "?page=1&page_size=50&status=active",
                headers, "位置层级列表-状态过滤",
            ),
        ]

    payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "database": PERF_DB,
        "iterations_per_endpoint": ITERATIONS,
        "warmup": WARMUP,
        "scale": SCALE,
        "results": results,
    }
    out = REPO_ROOT / "docs" / "releases" / "v0.7.0" / "perf_raw.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2))

    print()
    print("| 端点 | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) | 错误 | 查询/请求 |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for row in results:
        print(
            f"| {row['label']} | {row['p50_ms']} | {row['p95_ms']} | "
            f"{row['p99_ms']} | {row['max_ms']} | {row['errors']} | "
            f"{row['queries_per_request']} |"
        )
    print(f"\n[perf] raw data -> {out}")

    # drop the throwaway database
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
    admin.dispose()
    print(f"[perf] dropped {PERF_DB}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
