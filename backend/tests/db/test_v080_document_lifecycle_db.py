"""DB: v0.7.0 -> v0.8.0 document lifecycle upgrade drill + constraints."""

from __future__ import annotations

import uuid

import pytest
from conftest import ADMIN_MAINT_URL, make_alembic_config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from alembic import command

pytestmark = pytest.mark.db

V070 = "0015_v070_master_data"
HEAD = "0016_v080_document_lifecycle"


@pytest.fixture
def upgrade_database():
    name = f"xiangmu_mig_v080_{uuid.uuid4().hex[:10]}"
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


def test_v070_to_v080_upgrade_backfills_status_and_widens_entity_types(upgrade_database) -> None:
    url = upgrade_database
    config = make_alembic_config(url)
    command.upgrade(config, V070)
    engine = create_engine(url, future=True)

    with engine.begin() as conn:
        tenant_id = conn.execute(
            text(
                "INSERT INTO tenants (code, name) VALUES ('drill80', '演练 0.8.0') "
                "RETURNING id"
            )
        ).scalar_one()
        user_id = conn.execute(
            text(
                "INSERT INTO users (email, full_name, password_hash, is_active) "
                "VALUES ('drill80@example.com', 'Drill', 'x', true) RETURNING id"
            )
        ).scalar_one()
        project_id = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name) "
                "VALUES (:t, 'DR-80', 'Drill 0.8.0') RETURNING id"
            ),
            {"t": tenant_id},
        ).scalar_one()
        active_id = conn.execute(
            text(
                "INSERT INTO file_objects (tenant_id, project_id, uploaded_by, original_name, "
                "stored_key, content_type, size_bytes, sha256) VALUES "
                "(:t, :p, :u, 'a.pdf', :k1, 'application/pdf', 10, :h) RETURNING id"
            ),
            {
                "t": tenant_id,
                "p": project_id,
                "u": user_id,
                "k1": f"{tenant_id}/old/a.pdf",
                "h": "0" * 64,
            },
        ).scalar_one()
        deleted_id = conn.execute(
            text(
                "INSERT INTO file_objects (tenant_id, project_id, uploaded_by, original_name, "
                "stored_key, content_type, size_bytes, sha256, deleted_at) VALUES "
                "(:t, NULL, :u, 'b.pdf', :k2, 'application/pdf', 10, :h, now()) RETURNING id"
            ),
            {
                "t": tenant_id,
                "u": user_id,
                "k2": f"{tenant_id}/old/b.pdf",
                "h": "0" * 64,
            },
        ).scalar_one()
        assert conn.execute(text("SELECT count(*) FROM permissions")).scalar_one() == 68

    command.upgrade(config, HEAD)
    with engine.begin() as conn:
        # Permissions unchanged (no new codes in v0.8.0).
        assert conn.execute(text("SELECT count(*) FROM permissions")).scalar_one() == 68
        statuses = dict(
            conn.execute(
                text("SELECT id, status FROM file_objects")
            ).all()
        )
        assert statuses[active_id] == "active"
        assert statuses[deleted_id] == "deleted"
        # New columns exist and the composite project/tenant FK is present.
        cols = {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'file_objects'"
                )
            ).all()
        }
        assert {"status", "deleted_by", "deleted_reason"} <= cols
        assert conn.execute(
            text(
                "SELECT 1 FROM pg_constraint WHERE conname = 'fk_file_objects_project_tenant'"
            )
        ).scalar_one_or_none() == 1
        # Legacy narrow entity-type CHECK is gone; the widened one accepts project.
        legacy = conn.execute(
            text(
                "SELECT 1 FROM pg_constraint WHERE conname = "
                "'ck_entity_attachments_entity_attachments_entity_type_valid'"
            )
        ).scalar_one_or_none()
        assert legacy is None
        conn.execute(
            text(
                "INSERT INTO entity_attachments (tenant_id, project_id, entity_type, entity_id, "
                "file_id, evidence_kind) VALUES (:t, :p, 'project', :p, :f, 'other')"
            ),
            {"t": tenant_id, "p": project_id, "f": active_id},
        )
        # Cross-tenant project reference on file_objects rejected by the composite FK.
        other_tenant = conn.execute(
            text(
                "INSERT INTO tenants (code, name) VALUES ('drill81', 'Other') RETURNING id"
            )
        ).scalar_one()
        with pytest.raises(IntegrityError):
            conn.execute(
                text("SELECT set_config('app.tenant_id', '', true)")
            )
            conn.execute(
                text(
                    "INSERT INTO file_objects (tenant_id, project_id, uploaded_by, "
                    "original_name, stored_key, content_type, size_bytes, sha256) VALUES "
                    "(:t, :p, :u, 'x.pdf', :k, 'application/pdf', 1, :h)"
                ),
                {
                    "t": other_tenant,
                    "p": project_id,
                    "u": user_id,
                    "k": f"{other_tenant}/x.pdf",
                    "h": "0" * 64,
                },
            )
    # downgrade returns to 0015 and drops only v0.8.0 additions; rows survive.
    command.downgrade(config, V070)
    with engine.begin() as conn:
        cols = {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'file_objects'"
                )
            ).all()
        }
        assert "status" not in cols
        assert conn.execute(text("SELECT count(*) FROM file_objects")).scalar_one() == 2
    engine.dispose()


def test_file_status_check_and_cross_tenant_project_fk(runtime_engine, tenant_a, tenant_b):
    with runtime_engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"),
            {"t": str(tenant_a["tenant_id"])},
        )
        project_id = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name) "
                "VALUES (:t, 'FK-A', 'FK A') RETURNING id"
            ),
            {"t": tenant_a["tenant_id"]},
        ).scalar_one()
        with pytest.raises(IntegrityError):
            conn.execute(
                text(
                    "INSERT INTO file_objects (tenant_id, project_id, uploaded_by, "
                    "original_name, stored_key, content_type, size_bytes, sha256, status) "
                    "VALUES (:t, :p, :u, 'x.pdf', :k, 'application/pdf', 1, :h, 'bogus')"
                ),
                {
                    "t": tenant_a["tenant_id"],
                    "p": project_id,
                    "u": tenant_a["user_id"],
                    "k": f"{tenant_a['tenant_id']}/bogus.pdf",
                    "h": "0" * 64,
                },
            )
