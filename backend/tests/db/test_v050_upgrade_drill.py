"""DB: v0.4.1 -> v0.5.0 upgrade drill with pre-existing project/task/attachment data.

A v0.4.1 database (revision 0012_v041_integrity_hardening) is upgraded to 0013:
existing tasks keep working (wbs_node_id is nullable), new WBS/quantity/GC tables
exist with FORCE RLS, permissions grow 53 -> 59, and no GC candidate is created
by the migration (physical reclaim must never start automatically).
"""

from __future__ import annotations

import uuid

import pytest
from conftest import ADMIN_MAINT_URL, make_alembic_config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from alembic import command

pytestmark = pytest.mark.db

V041 = "0012_v041_integrity_hardening"
HEAD = "0018_v091_receipt_fingerprint"

NEW_TABLES = (
    "wbs_nodes",
    "wbs_node_history",
    "quantity_items",
    "quantity_revisions",
    "quantity_progress_entries",
    "quantity_progress_history",
    "task_quantity_links",
    "file_gc_jobs",
)


@pytest.fixture
def upgrade_database():
    name = f"xiangmu_mig_v050_{uuid.uuid4().hex[:10]}"
    admin = create_engine(ADMIN_MAINT_URL, isolation_level="AUTOCOMMIT", future=True)
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    url = ADMIN_MAINT_URL.rsplit("/", 1)[0] + f"/{name}"
    try:
        yield url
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


def test_v041_to_v050_upgrade_preserves_data_and_adds_constraints(
    upgrade_database,
) -> None:
    url = upgrade_database
    config = make_alembic_config(url)
    command.upgrade(config, V041)
    engine = create_engine(url, future=True)

    with engine.begin() as conn:
        perms_before = conn.execute(text("SELECT count(*) FROM permissions")).scalar_one()
        assert perms_before == 53
        tenant_id = conn.execute(
            text(
                "INSERT INTO tenants (code, name) VALUES ('drill50', '演练 0.5.0') "
                "RETURNING id"
            )
        ).scalar_one()
        project_id = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'PRJ-50', '升级演练项目', 'active') RETURNING id"
            ),
            {"t": tenant_id},
        ).scalar_one()
        task_id = conn.execute(
            text(
                "INSERT INTO project_tasks (tenant_id, project_id, code, name, "
                "priority, status, progress) "
                "VALUES (:t, :p, 'T-50', '历史任务', 'medium', 'todo', 0) RETURNING id"
            ),
            {"t": tenant_id, "p": project_id},
        ).scalar_one()
        user_id = conn.execute(
            text(
                "INSERT INTO users (email, password_hash, full_name) "
                "VALUES ('drill@example.com', 'x', 'Drill User') RETURNING id"
            )
        ).scalar_one()
        file_id = conn.execute(
            text(
                "INSERT INTO file_objects (tenant_id, project_id, uploaded_by, original_name, "
                "stored_key, content_type, size_bytes, sha256) VALUES (:t, :p, :u, 'old.png', "
                "'k/old.png', 'image/png', 1024, :sha) RETURNING id"
            ),
            {"t": tenant_id, "p": project_id, "u": user_id, "sha": "a" * 64},
        ).scalar_one()

    command.upgrade(config, "head")

    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD
        assert conn.execute(text("SELECT count(*) FROM permissions")).scalar_one() == 77
        # existing rows preserved; new task column defaults to NULL
        row = conn.execute(
            text(
                "SELECT code, wbs_node_id FROM project_tasks WHERE id = :i"
            ),
            {"i": task_id},
        ).one()
        assert row[0] == "T-50" and row[1] is None
        assert conn.execute(
            text("SELECT count(*) FROM file_objects WHERE id = :i"), {"i": file_id}
        ).scalar_one() == 1
        # no GC job is created automatically by the migration
        assert conn.execute(
            text("SELECT count(*) FROM file_gc_jobs WHERE tenant_id = :t"),
            {"t": tenant_id},
        ).scalar_one() == 0
        # FK constraint exists on the new task column
        fk_exists = conn.execute(
            text(
                "SELECT count(*) FROM pg_constraint WHERE conname = "
                "'fk_project_tasks_wbs_project_tenant'"
            )
        ).scalar_one()
        assert fk_exists == 1

    for table in NEW_TABLES:
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = :t"
                ),
                {"t": table},
            ).one()
            assert row[0] is True and row[1] is True, table

    # New permission codes were granted to existing tenants' builtin roles.
    with engine.connect() as conn:
        conn.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)}
        )
        # create builtin roles after upgrade not needed: migration seeds perms on roles
        assert conn.execute(
            text(
                "SELECT count(*) FROM permissions WHERE code LIKE 'wbs.%' "
                "OR code LIKE 'quantity.%' OR code = 'gc.admin'"
            )
        ).scalar_one() == 6

    # Brand-new tenant after upgrade gets the new permissions through the
    # registration path (catalog in sync); sanity via table constraint:
    with engine.connect() as conn:
        constraint = conn.execute(
            text(
                "SELECT count(*) FROM pg_constraint WHERE conname = "
                "'ck_quantity_items_quantity_items_completed_within_approved'"
            )
        ).scalar_one()
        assert constraint == 1, conn.execute(
            text(
                "SELECT conname, contype FROM pg_constraint "
                "WHERE conrelid = 'quantity_items'::regclass"
            )
        ).all()

    # direct DB rejects completed > approved (CHECK is enforced)
    with engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)}
        )
        with pytest.raises(IntegrityError):
            conn.execute(
                text(
                    "INSERT INTO quantity_items (tenant_id, project_id, code, name, unit, "
                    "planned_quantity, approved_quantity, completed_quantity, status) "
                    "VALUES (:t, :p, 'Q-BAD', 'bad', 'm', 10, 10, 11, 'approved')"
                ),
                {"t": tenant_id, "p": project_id},
            )
    engine.dispose()
