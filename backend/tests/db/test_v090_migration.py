"""DB: v0.8.0 -> v0.9.0 upgrade/downgrade preserves existing data."""

from __future__ import annotations

import uuid

import pytest
from conftest import ADMIN_MAINT_URL, make_alembic_config
from sqlalchemy import create_engine, text

from alembic import command

pytestmark = pytest.mark.db

HEAD = "0018_v091_receipt_fingerprint"
PREV = "0016_v080_document_lifecycle"
NEW_TABLES = (
    "contracts",
    "contract_versions",
    "contract_changes",
    "payment_plans",
    "payment_receipts",
    "cost_categories",
    "project_cost_records",
    "cost_record_history",
)


@pytest.fixture
def drill_database():
    name = f"xiangmu_mig_v090_{uuid.uuid4().hex[:10]}"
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


def test_v090_upgrade_downgrade_preserves_v080_data(drill_database):
    config = make_alembic_config(drill_database)
    command.upgrade(config, PREV)
    engine = create_engine(drill_database, future=True)
    with engine.begin() as conn:
        tenant_id = conn.execute(
            text("INSERT INTO tenants (code, name) VALUES ('drill90', '演练 0.9.0') RETURNING id")
        ).scalar_one()
        assert conn.execute(text("SELECT to_regclass('public.contracts')")).scalar_one() is None
        assert conn.execute(text("SELECT count(*) FROM permissions")).scalar_one() == 68

    command.upgrade(config, HEAD)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD
        assert conn.execute(text("SELECT count(*) FROM permissions")).scalar_one() == 77
        assert (
            conn.execute(
                text("SELECT name FROM tenants WHERE id = :t"), {"t": tenant_id}
            ).scalar_one()
            == "演练 0.9.0"
        )
        for table in NEW_TABLES:
            assert (
                conn.execute(text(f"SELECT to_regclass('public.{table}')")).scalar_one() is not None
            )

    command.downgrade(config, PREV)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == PREV
        assert conn.execute(text("SELECT count(*) FROM permissions")).scalar_one() == 68
        assert (
            conn.execute(
                text("SELECT name FROM tenants WHERE id = :t"), {"t": tenant_id}
            ).scalar_one()
            == "演练 0.9.0"
        )
        for table in NEW_TABLES:
            assert conn.execute(text(f"SELECT to_regclass('public.{table}')")).scalar_one() is None

    command.upgrade(config, HEAD)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD
        assert conn.execute(text("SELECT count(*) FROM permissions")).scalar_one() == 77
    engine.dispose()
