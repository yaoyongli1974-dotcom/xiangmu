"""DB: v0.4.0 -> v0.4.1 upgrade drill with pre-existing business data.

A v0.4.0 database (revision 0011_v040_construction_quality) already carries
equipment-point bindings without a project_id column. Migration 0012 must add
and backfill project_id, replace tenant-only FKs with project-composite FKs,
and add the partial unique index / status CHECKs — without losing rows.
"""

from __future__ import annotations

import uuid

import pytest
from conftest import ADMIN_MAINT_URL, make_alembic_config
from sqlalchemy import create_engine, text

from alembic import command

pytestmark = pytest.mark.db

V040 = "0011_v040_construction_quality"
HEAD = "0012_v041_integrity_hardening"


@pytest.fixture
def upgrade_database():
    name = f"xiangmu_mig_v041_{uuid.uuid4().hex[:10]}"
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


def _seed_v040_data(url: str) -> dict[str, object]:
    engine = create_engine(url, future=True)
    ids: dict[str, object] = {}
    with engine.begin() as conn:
        tenant_id = conn.execute(
            text(
                "INSERT INTO tenants (code, name) "
                "VALUES ('drill41', '演练 0.4.1') RETURNING id"
            )
        ).scalar_one()
        project_id = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'PRJ-41', '升级演练项目', 'active') RETURNING id"
            ),
            {"t": tenant_id},
        ).scalar_one()
        equipment_id = conn.execute(
            text(
                "INSERT INTO equipment (tenant_id, project_id, code, name, category, quantity) "
                "VALUES (:t, :p, 'EQ-41', '摄像机', 'equipment', 1) RETURNING id"
            ),
            {"t": tenant_id, "p": project_id},
        ).scalar_one()
        point_id = conn.execute(
            text(
                "INSERT INTO location_points (tenant_id, project_id, code, name) "
                "VALUES (:t, :p, 'PT-41', '点位') RETURNING id"
            ),
            {"t": tenant_id, "p": project_id},
        ).scalar_one()
        binding_id = conn.execute(
            text(
                "INSERT INTO equipment_point_bindings "
                "(tenant_id, equipment_id, point_id, quantity) "
                "VALUES (:t, :e, :pt, 2) RETURNING id"
            ),
            {"t": tenant_id, "e": equipment_id, "pt": point_id},
        ).scalar_one()
        ids.update(
            tenant=tenant_id,
            project=project_id,
            equipment=equipment_id,
            point=point_id,
            binding=binding_id,
        )
    engine.dispose()
    return ids


def test_v040_to_v041_upgrade_preserves_bindings_and_adds_constraints(upgrade_database):
    _, url = upgrade_database
    config = make_alembic_config(url)
    command.upgrade(config, V040)
    ids = _seed_v040_data(url)

    command.upgrade(config, HEAD)

    engine = create_engine(url, future=True)
    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD
        )

        # Binding preserved, project_id backfilled from the equipment row.
        row = conn.execute(
            text(
                "SELECT tenant_id, project_id, equipment_id, point_id, quantity "
                "FROM equipment_point_bindings WHERE id = :id"
            ),
            {"id": ids["binding"]},
        ).one()
        assert row.tenant_id == ids["tenant"]
        assert row.project_id == ids["project"]
        assert row.quantity == 2

        # Composite FKs + project/support indexes exist.
        names = {
            r.conname
            for r in conn.execute(
                text(
                "SELECT conname FROM pg_constraint "
                "WHERE conrelid = 'equipment_point_bindings'::regclass"
            )
            )
        }
        assert "fk_equipment_point_bindings_equipment_project_tenant" in names
        assert "fk_equipment_point_bindings_point_project_tenant" in names
        assert "fk_equipment_point_bindings_project_tenant" in names

        assert conn.execute(
            text(
                "SELECT 1 FROM pg_indexes WHERE indexname = 'uq_entity_attachments_active'"
            )
        ).scalar_one_or_none() == 1
        assert conn.execute(
            text(
                "SELECT 1 FROM pg_constraint "
                "WHERE conname = 'construction_records_status_timestamp'"
            )
        ).scalar_one_or_none() == 1
        assert conn.execute(
            text(
                "SELECT 1 FROM pg_constraint "
                "WHERE conname = 'project_tasks_submitted_at_status'"
            )
        ).scalar_one_or_none() == 1

        # Permission catalog unchanged and RLS still forced on the new tables.
        assert conn.execute(text("SELECT count(*) FROM permissions")).scalar_one() == 53
        for table in (
            "issue_rectifications",
            "issue_reinspections",
            "entity_attachments",
        ):
            assert conn.execute(
                text(
                    "SELECT relforcerowsecurity FROM pg_class WHERE oid = to_regclass(:r)"
                ),
                {"r": table},
            ).scalar_one() is True

    # A same-project binding to a second point still works after the FK upgrade.
    with engine.begin() as conn:
        point2 = conn.execute(
            text(
                "INSERT INTO location_points (tenant_id, project_id, code, name) "
                "VALUES (:t, :p, 'PT-41B', '二号点位') RETURNING id"
            ),
            {"t": ids["tenant"], "p": ids["project"]},
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO equipment_point_bindings "
                "(tenant_id, project_id, equipment_id, point_id, quantity) "
                "VALUES (:t, :p, :e, :pt, 3)"
            ),
            {
                "t": ids["tenant"],
                "p": ids["project"],
                "e": ids["equipment"],
                "pt": point2,
            },
        )
    engine.dispose()
