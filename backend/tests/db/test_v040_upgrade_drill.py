"""DB: v0.3.1 -> v0.4.0 upgrade drill with pre-existing business data.

Mirrors the production upgrade path: a v0.3.1 database (revision
0010_v031_integrity_hardening) already carries tenants/projects/tasks/issues/
construction records. The v0.4.0 migration must preserve every existing row
unchanged while adding the new columns/tables, permissions and RLS.
"""

from __future__ import annotations

import uuid

import pytest
from conftest import ADMIN_MAINT_URL, make_alembic_config
from sqlalchemy import create_engine, text

from alembic import command

pytestmark = pytest.mark.db

V031 = "0010_v031_integrity_hardening"
HEAD = "0011_v040_construction_quality"

NEW_TABLES = ("issue_rectifications", "issue_reinspections", "entity_attachments")


@pytest.fixture
def upgrade_database():
    name = f"xiangmu_mig_drill_{uuid.uuid4().hex[:10]}"
    admin = create_engine(ADMIN_MAINT_URL, isolation_level="AUTOCOMMIT", future=True)
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    url = ADMIN_MAINT_URL.rsplit("/", 1)[0] + f"/{name}"
    try:
        yield name, url
    finally:
        with admin.connect() as connection:
            connection.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :name AND pid <> pg_backend_pid()"
                ),
                {"name": name},
            )
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        admin.dispose()


def _seed_v031_data(url: str) -> dict[str, object]:
    engine = create_engine(url, future=True)
    ids: dict[str, object] = {}
    with engine.begin() as conn:
        tenant_id = conn.execute(
            text("INSERT INTO tenants (code, name) VALUES ('drill', '演练租户') RETURNING id")
        ).scalar_one()
        org_id = conn.execute(
            text(
                "INSERT INTO organizations (tenant_id, code, name, path) "
                "VALUES (:t, 'ORG-DRILL', '演练组织', '/ORG-DRILL') RETURNING id"
            ),
            {"t": tenant_id},
        ).scalar_one()
        project_id = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'PRJ-DRILL', '升级演练项目', 'active') RETURNING id"
            ),
            {"t": tenant_id},
        ).scalar_one()
        task_id = conn.execute(
            text(
                "INSERT INTO project_tasks (tenant_id, project_id, code, name, status) "
                "VALUES (:t, :p, 'T-001', '桥架安装', 'in_progress') RETURNING id"
            ),
            {"t": tenant_id, "p": project_id},
        ).scalar_one()
        issue_id = conn.execute(
            text(
                "INSERT INTO project_issues (tenant_id, project_id, code, title, kind, "
                "severity, status) "
                "VALUES (:t, :p, 'I-001', '线缆敷设缺陷', 'issue', 'high', 'open') "
                "RETURNING id"
            ),
            {"t": tenant_id, "p": project_id},
        ).scalar_one()
        record_id = conn.execute(
            text(
                "INSERT INTO construction_records (tenant_id, project_id, task_id, content) "
                "VALUES (:t, :p, :task, '完成三层桥架 120 米敷设') RETURNING id"
            ),
            {"t": tenant_id, "p": project_id, "task": task_id},
        ).scalar_one()
        ids.update(
            tenant_id=tenant_id,
            org_id=org_id,
            project_id=project_id,
            task_id=task_id,
            issue_id=issue_id,
            record_id=record_id,
        )
    engine.dispose()
    return ids


def test_upgrade_from_v031_with_data(upgrade_database):
    _name, url = upgrade_database
    config = make_alembic_config(url)
    command.upgrade(config, V031)

    engine = create_engine(url, future=True)
    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == V031
        )
        # v0.3.1 permission catalog size before the v0.4.0 seed.
        assert conn.execute(
            text("SELECT count(*) FROM permissions")).scalar_one() == 44
        assert conn.execute(
            text("SELECT to_regclass('public.issue_rectifications')")
        ).scalar_one() is None

    ids = _seed_v031_data(url)

    command.upgrade(config, HEAD)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD

        # Existing rows survive byte-for-byte on their identity columns.
        assert conn.execute(
            text("SELECT code, name, status FROM projects WHERE id = :i"), {"i": ids["project_id"]}
        ).one() == ("PRJ-DRILL", "升级演练项目", "active")
        assert conn.execute(
            text("SELECT code, name, status FROM project_tasks WHERE id = :i"),
            {"i": ids["task_id"]},
        ).one() == ("T-001", "桥架安装", "in_progress")
        assert conn.execute(
            text("SELECT code, title, status FROM project_issues WHERE id = :i"),
            {"i": ids["issue_id"]},
        ).one() == ("I-001", "线缆敷设缺陷", "open")
        assert conn.execute(
            text("SELECT content, status FROM construction_records WHERE id = :i"),
            {"i": ids["record_id"]},
        ).one() == ("完成三层桥架 120 米敷设", "recorded")

        # New columns exist and legacy rows get the documented defaults.
        assert conn.execute(
            text("SELECT task_type FROM project_tasks WHERE id = :i"), {"i": ids["task_id"]}
        ).scalar_one() == "general"
        assert conn.execute(
            text("SELECT version FROM project_tasks WHERE id = :i"), {"i": ids["task_id"]}
        ).scalar_one() == 1
        assert conn.execute(
            text("SELECT record_code IS NOT NULL FROM construction_records WHERE id = :i"),
            {"i": ids["record_id"]},
        ).scalar_one() is True
        assert conn.execute(
            text("SELECT issue_type FROM project_issues WHERE id = :i"), {"i": ids["issue_id"]}
        ).scalar_one() == "construction"

        # New tables + permissions + RLS/FORCE RLS.
        for table in NEW_TABLES:
            assert conn.execute(
                text("SELECT to_regclass(:reg)"), {"reg": f"public.{table}"}
            ).scalar_one() is not None
            assert conn.execute(
                text(
                    "SELECT relrowsecurity AND relforcerowsecurity FROM pg_class "
                    "WHERE oid = to_regclass(:reg)"
                ),
                {"reg": f"public.{table}"},
            ).scalar_one() is True
            assert conn.execute(
                text(
                    "SELECT count(*) FROM pg_policies WHERE tablename = :t "
                    "AND policyname = :p"
                ),
                {"t": table, "p": f"p_{table}_tenant_isolation"},
            ).scalar_one() == 1
        assert conn.execute(text("SELECT count(*) FROM permissions")).scalar_one() == 53
        assert conn.execute(
            text("SELECT count(*) FROM roles WHERE code = 'quality_inspector'")
        ).scalar_one() == 1
    engine.dispose()
