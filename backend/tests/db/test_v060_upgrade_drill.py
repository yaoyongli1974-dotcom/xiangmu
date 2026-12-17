"""DB: v0.5.0 -> v0.6.0 upgrade drill with pre-existing issue/equipment data.

A v0.5.0 database (revision 0013_v050_project_execution) is upgraded to
0014_v060_commissioning:

* existing rows are preserved and the three new ``project_issues`` object
  links stay NULL (additive columns only);
* the four new tables exist with ENABLE + FORCE RLS and an append-only
  ``commissioning_history``;
* permissions grow 59 -> 64;
* the evidence entity-type CHECK is widened, never narrowed;
* no commissioning task or acceptance is invented by the migration.
"""

from __future__ import annotations

import uuid

import pytest
from conftest import ADMIN_MAINT_URL, make_alembic_config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from alembic import command

pytestmark = pytest.mark.db

V050 = "0013_v050_project_execution"
HEAD = "0018_v091_receipt_fingerprint"

NEW_TABLES = (
    "commissioning_tasks",
    "commissioning_items",
    "commissioning_history",
    "acceptances",
)


@pytest.fixture
def upgrade_database():
    name = f"xiangmu_mig_v060_{uuid.uuid4().hex[:10]}"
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


def test_v050_to_v060_upgrade_preserves_data_and_adds_loop(
    upgrade_database,
) -> None:
    url = upgrade_database
    config = make_alembic_config(url)
    command.upgrade(config, V050)
    engine = create_engine(url, future=True)

    with engine.begin() as conn:
        perms_before = conn.execute(text("SELECT count(*) FROM permissions")).scalar_one()
        assert perms_before == 59
        tenant_id = conn.execute(
            text("INSERT INTO tenants (code, name) VALUES ('drill60', '演练 0.6.0') RETURNING id")
        ).scalar_one()
        project_id = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'P-60', 'v0.6.0 演练', 'active') RETURNING id"
            ),
            {"t": tenant_id},
        ).scalar_one()
        issue_id = conn.execute(
            text(
                "INSERT INTO project_issues (tenant_id, project_id, code, title, status) "
                "VALUES (:t, :p, 'QI-OLD', '既有问题', 'open') RETURNING id"
            ),
            {"t": tenant_id, "p": project_id},
        ).scalar_one()
        system_id = conn.execute(
            text(
                "INSERT INTO engineering_systems "
                "(tenant_id, project_id, code, name, path) "
                "VALUES (:t, :p, 'SYS-OLD', '既有系统', 'SYS-OLD') RETURNING id"
            ),
            {"t": tenant_id, "p": project_id},
        ).scalar_one()
        equipment_id = conn.execute(
            text(
                "INSERT INTO equipment (tenant_id, project_id, code, name) "
                "VALUES (:t, :p, 'EQ-OLD', '既有设备') RETURNING id"
            ),
            {"t": tenant_id, "p": project_id},
        ).scalar_one()

    command.upgrade(config, "head")

    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD
        assert conn.execute(text("SELECT count(*) FROM permissions")).scalar_one() == 77

        # pre-existing business rows survive untouched
        row = conn.execute(
            text(
                "SELECT code, title, status, system_id, point_id, equipment_id "
                "FROM project_issues WHERE id = :i"
            ),
            {"i": issue_id},
        ).one()
        assert row[0] == "QI-OLD" and row[1] == "既有问题" and row[2] == "open"
        assert row[3] is None and row[4] is None and row[5] is None

        # new tables exist, are empty and carry forced RLS
        for table in NEW_TABLES:
            exists = conn.execute(
                text(
                    "SELECT count(*) FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relname = :t"
                ),
                {"t": table},
            ).scalar_one()
            assert exists == 1, table
            rls = conn.execute(
                text(
                    "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                    "WHERE relname = :t"
                ),
                {"t": table},
            ).one()
            assert rls[0] and rls[1], f"{table} must be FORCE RLS"
            count = conn.execute(
                text(f"SELECT count(*) FROM {table}")  # noqa: S608 - fixed table names
            ).scalar_one()
            assert count == 0, f"{table} must start empty"

        # the three new issue columns have their composite FKs
        for name in (
            "fk_project_issues_system_project_tenant",
            "fk_project_issues_point_project_tenant",
            "fk_project_issues_equipment_project_tenant",
        ):
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM pg_constraint WHERE conname = :n"
                    ),
                    {"n": name},
                ).scalar_one()
                == 1
            ), name

        # the evidence entity-type CHECK now accepts the new object types
        check_sql = conn.execute(
            text(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conname = 'entity_attachments_entity_type_valid'"
            )
        ).scalar_one()
        assert "commissioning_task" in check_sql
        assert "acceptance" in check_sql
        assert "quality_issue" in check_sql  # never narrowed

        # history table is append-only for the runtime role
        grants = conn.execute(
            text(
                "SELECT privilege_type FROM information_schema.role_table_grants "
                "WHERE table_name = 'commissioning_history' "
                "AND grantee = 'app_runtime' ORDER BY privilege_type"
            )
        ).all()
        assert [row[0] for row in grants] == ["INSERT", "SELECT"]

        # the old issue can now be linked to the new object columns
        conn.execute(
            text(
                "UPDATE project_issues SET system_id = :s, equipment_id = :e "
                "WHERE id = :i"
            ),
            {"s": system_id, "e": equipment_id, "i": issue_id},
        )
    engine.dispose()


def test_v060_upgrade_rejects_cross_project_issue_link(upgrade_database) -> None:
    """The new FKs must be enforced right after the upgrade, not only in code."""
    url = upgrade_database
    config = make_alembic_config(url)
    command.upgrade(config, V050)
    engine = create_engine(url, future=True)

    with engine.begin() as conn:
        tenant_id = conn.execute(
            text("INSERT INTO tenants (code, name) VALUES ('drill60b', '演练B') RETURNING id")
        ).scalar_one()
        pid_a = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'P-A', 'A', 'active') RETURNING id"
            ),
            {"t": tenant_id},
        ).scalar_one()
        pid_b = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'P-B', 'B', 'active') RETURNING id"
            ),
            {"t": tenant_id},
        ).scalar_one()
        issue_id = conn.execute(
            text(
                "INSERT INTO project_issues (tenant_id, project_id, code, title) "
                "VALUES (:t, :p, 'QI-B', 'x') RETURNING id"
            ),
            {"t": tenant_id, "p": pid_b},
        ).scalar_one()
        foreign_system = conn.execute(
            text(
                "INSERT INTO engineering_systems "
                "(tenant_id, project_id, code, name, path) "
                "VALUES (:t, :p, 'SYS-A', 'A', 'SYS-A') RETURNING id"
            ),
            {"t": tenant_id, "p": pid_a},
        ).scalar_one()

    command.upgrade(config, "head")

    with engine.begin() as conn:
        with pytest.raises(IntegrityError):
            conn.execute(
                text(
                    "UPDATE project_issues SET system_id = :s WHERE id = :i"
                ),
                {"s": foreign_system, "i": issue_id},
            )
    engine.dispose()


def test_v060_downgrade_to_v050_removes_only_new_objects(upgrade_database) -> None:
    url = upgrade_database
    config = make_alembic_config(url)
    command.upgrade(config, V050)

    with create_engine(url, future=True).begin() as conn:
        tenant_id = conn.execute(
            text("INSERT INTO tenants (code, name) VALUES ('drill60c', '演练C') RETURNING id")
        ).scalar_one()
        project_id = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'P-C', 'C', 'active') RETURNING id"
            ),
            {"t": tenant_id},
        ).scalar_one()
        issue_id = conn.execute(
            text(
                "INSERT INTO project_issues (tenant_id, project_id, code, title) "
                "VALUES (:t, :p, 'QI-C', 'keep me') RETURNING id"
            ),
            {"t": tenant_id, "p": project_id},
        ).scalar_one()

    command.upgrade(config, "head")
    command.downgrade(config, V050)

    with create_engine(url, future=True).connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == V050
        for table in NEW_TABLES:
            exists = conn.execute(
                text(
                    "SELECT count(*) FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relname = :t"
                ),
                {"t": table},
            ).scalar_one()
            assert exists == 0, f"{table} must be dropped by downgrade"
        # pre-existing business data survives the downgrade
        assert (
            conn.execute(
                text("SELECT title FROM project_issues WHERE id = :i"), {"i": issue_id}
            ).scalar_one()
            == "keep me"
        )
        # the widened CHECK is restored to the v0.5.0 vocabulary
        check_sql = conn.execute(
            text(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conname = 'entity_attachments_entity_type_valid'"
            )
        ).scalar_one()
        assert "commissioning_task" not in check_sql
        assert "quality_issue" in check_sql
        assert (
            conn.execute(text("SELECT count(*) FROM permissions")).scalar_one() == 59
        )
