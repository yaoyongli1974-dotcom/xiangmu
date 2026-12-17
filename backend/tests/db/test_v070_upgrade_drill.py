"""DB: v0.6.0 -> v0.7.0 master-data upgrade drill with pre-existing ledgers.

A v0.6.0 database (revision 0014_v060_commissioning) is upgraded to
0015_v070_master_data:

* the two new master-data tables exist, start empty and carry FORCE RLS;
* ``equipment.model_id`` and ``location_points.location_id`` are added as
  nullable columns — pre-existing rows stay NULL and are never rewritten;
* the three composite foreign keys are present, so a cross-project or
  cross-tenant reference is rejected by the database;
* permissions grow 64 -> 68;
* downgrade returns to 0014 without losing any business row.
"""

from __future__ import annotations

import uuid

import pytest
from conftest import ADMIN_MAINT_URL, make_alembic_config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from alembic import command

pytestmark = pytest.mark.db

V060 = "0014_v060_commissioning"
HEAD = "0018_v091_receipt_fingerprint"

NEW_TABLES = (
    "equipment_models",
    "locations",
)

NEW_FKS = (
    "fk_equipment_model_project_tenant",
    "fk_location_points_location_project_tenant",
    "fk_locations_parent_project_tenant",
)


@pytest.fixture
def upgrade_database():
    name = f"xiangmu_mig_v070_{uuid.uuid4().hex[:10]}"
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


def test_v060_to_v070_upgrade_adds_master_data_without_touching_rows(
    upgrade_database,
) -> None:
    url = upgrade_database
    config = make_alembic_config(url)
    command.upgrade(config, V060)
    engine = create_engine(url, future=True)

    with engine.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM permissions")).scalar_one() == 64
        tenant_id = conn.execute(
            text(
                "INSERT INTO tenants (code, name) VALUES ('drill70', '演练 0.7.0') "
                "RETURNING id"
            )
        ).scalar_one()
        project_id = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'P-70', 'v0.7.0 演练', 'active') RETURNING id"
            ),
            {"t": tenant_id},
        ).scalar_one()
        other_project_id = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'P-70-B', 'v0.7.0 演练 B', 'active') RETURNING id"
            ),
            {"t": tenant_id},
        ).scalar_one()
        equipment_id = conn.execute(
            text(
                "INSERT INTO equipment (tenant_id, project_id, code, name) "
                "VALUES (:t, :p, 'EQ-OLD', '既有设备') RETURNING id"
            ),
            {"t": tenant_id, "p": project_id},
        ).scalar_one()
        point_id = conn.execute(
            text(
                "INSERT INTO location_points (tenant_id, project_id, code, name) "
                "VALUES (:t, :p, 'PT-OLD', '既有点位') RETURNING id"
            ),
            {"t": tenant_id, "p": project_id},
        ).scalar_one()

    command.upgrade(config, "head")

    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            == HEAD
        )
        assert conn.execute(text("SELECT count(*) FROM permissions")).scalar_one() == 77

        # pre-existing ledger rows survive untouched, with NULL new links
        eq = conn.execute(
            text("SELECT code, name, model_id FROM equipment WHERE id = :i"),
            {"i": equipment_id},
        ).one()
        assert eq[0] == "EQ-OLD" and eq[1] == "既有设备" and eq[2] is None
        pt = conn.execute(
            text("SELECT code, name, location_id FROM location_points WHERE id = :i"),
            {"i": point_id},
        ).one()
        assert pt[0] == "PT-OLD" and pt[1] == "既有点位" and pt[2] is None

        # the new columns really exist and are nullable
        for table, column in (
            ("equipment", "model_id"),
            ("location_points", "location_id"),
        ):
            info = conn.execute(
                text(
                    "SELECT is_nullable FROM information_schema.columns "
                    "WHERE table_name = :t AND column_name = :c"
                ),
                {"t": table, "c": column},
            ).one()
            assert info[0] == "YES", f"{table}.{column} must be nullable"

        # new tables exist, are empty and carry forced RLS + a tenant policy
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
            policy = conn.execute(
                text(
                    "SELECT count(*) FROM pg_policies "
                    "WHERE tablename = :t AND policyname = :p"
                ),
                {"t": table, "p": f"p_{table}_tenant_isolation"},
            ).scalar_one()
            assert policy == 1, f"{table} must have the tenant isolation policy"
            count = conn.execute(
                text(f"SELECT count(*) FROM {table}")  # noqa: S608 - fixed table names
            ).scalar_one()
            assert count == 0, f"{table} must start empty"

        # composite foreign keys are in place
        for name in NEW_FKS:
            assert (
                conn.execute(
                    text("SELECT count(*) FROM pg_constraint WHERE conname = :n"),
                    {"n": name},
                ).scalar_one()
                == 1
            ), name

        # the runtime role may read/write the new tables
        for table in NEW_TABLES:
            granted = conn.execute(
                text(
                    "SELECT has_table_privilege('app_runtime', :t, 'INSERT') "
                    "AND has_table_privilege('app_runtime', :t, 'UPDATE')"
                ),
                {"t": table},
            ).scalar_one()
            assert granted, f"app_runtime must be able to write {table}"

        # linking inside the same project works
        model_id = conn.execute(
            text(
                "INSERT INTO equipment_models (tenant_id, project_id, code, name) "
                "VALUES (:t, :p, 'MD-OLD', '既有型号') RETURNING id"
            ),
            {"t": tenant_id, "p": project_id},
        ).scalar_one()
        location_id = conn.execute(
            text(
                "INSERT INTO locations (tenant_id, project_id, code, name, path) "
                "VALUES (:t, :p, 'LOC-1', '1号楼', 'LOC-1') RETURNING id"
            ),
            {"t": tenant_id, "p": project_id},
        ).scalar_one()
        conn.execute(
            text("UPDATE equipment SET model_id = :m WHERE id = :i"),
            {"m": model_id, "i": equipment_id},
        )
        conn.execute(
            text("UPDATE location_points SET location_id = :l WHERE id = :i"),
            {"l": location_id, "i": point_id},
        )

        # ... but a model/location of another project is rejected by the FK
        other_model = conn.execute(
            text(
                "INSERT INTO equipment_models (tenant_id, project_id, code, name) "
                "VALUES (:t, :p, 'MD-B', '他项目型号') RETURNING id"
            ),
            {"t": tenant_id, "p": other_project_id},
        ).scalar_one()
        with pytest.raises(IntegrityError):
            conn.execute(
                text("UPDATE equipment SET model_id = :m WHERE id = :i"),
                {"m": other_model, "i": equipment_id},
            )
        conn.rollback()

        # a location parent from another project is rejected too
        other_location = conn.execute(
            text(
                "INSERT INTO locations (tenant_id, project_id, code, name, path) "
                "VALUES (:t, :p, 'LOC-B', '他项目楼栋', 'LOC-B') RETURNING id"
            ),
            {"t": tenant_id, "p": other_project_id},
        ).scalar_one()
        with pytest.raises(IntegrityError):
            conn.execute(
                text(
                    "INSERT INTO locations (tenant_id, project_id, code, name, path, parent_id) "
                    "VALUES (:t, :p, 'LOC-2', '子节点', 'LOC-1/LOC-2', :parent)"
                ),
                {"t": tenant_id, "p": project_id, "parent": other_location},
            )
        conn.rollback()

    command.downgrade(config, V060)

    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            == V060
        )
        assert conn.execute(text("SELECT count(*) FROM permissions")).scalar_one() == 64

        # the new structures are gone, the business rows are not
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
        for table, column in (
            ("equipment", "model_id"),
            ("location_points", "location_id"),
        ):
            gone = conn.execute(
                text(
                    "SELECT count(*) FROM information_schema.columns "
                    "WHERE table_name = :t AND column_name = :c"
                ),
                {"t": table, "c": column},
            ).scalar_one()
            assert gone == 0, f"{table}.{column} must be dropped by downgrade"

        eq = conn.execute(
            text("SELECT code, name FROM equipment WHERE id = :i"),
            {"i": equipment_id},
        ).one()
        assert eq[0] == "EQ-OLD" and eq[1] == "既有设备"
        pt = conn.execute(
            text("SELECT code, name FROM location_points WHERE id = :i"),
            {"i": point_id},
        ).one()
        assert pt[0] == "PT-OLD" and pt[1] == "既有点位"

    engine.dispose()
