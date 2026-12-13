"""DB: incremental upgrade and dev downgrade paths."""

from __future__ import annotations

import uuid

import pytest
from conftest import ADMIN_MAINT_URL, make_alembic_config
from sqlalchemy import create_engine, text

from alembic import command

pytestmark = pytest.mark.db

HEAD = "0009_v030_engineering_equipment"


@pytest.fixture
def upgrade_database():
    name = f"xiangmu_mig_upgrade_{uuid.uuid4().hex[:10]}"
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


def test_upgrade_from_0003_to_head_then_downgrade(upgrade_database):
    _name, url = upgrade_database
    config = make_alembic_config(url)
    command.upgrade(config, "0003_rls_policies_and_triggers")

    engine = create_engine(url, future=True)
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one() == "0003_rls_policies_and_triggers"
        assert connection.execute(
            text("SELECT count(*) FROM pg_trigger WHERE tgname = 'trg_audit_append_only'")
        ).scalar_one() == 0
        # Permission catalog is seeded only by the last revision.
        assert connection.execute(text("SELECT count(*) FROM permissions")).scalar_one() == 0

    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one() == HEAD
        assert connection.execute(
            text("SELECT count(*) FROM pg_trigger WHERE tgname = 'trg_audit_append_only'")
        ).scalar_one() == 1
        assert connection.execute(text("SELECT count(*) FROM permissions")).scalar_one() == 44

    # Dev downgrade: data-destructive but must execute cleanly on an empty DB.
    command.downgrade(config, "base")
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT to_regclass('public.tenants')")
        ).scalar_one() is None
        assert connection.execute(
            text("SELECT to_regclass('public.projects')")
        ).scalar_one() is None
        assert connection.execute(text("SELECT count(*) FROM alembic_version")).scalar_one() == 0

    # Re-upgrade proves the path is repeatable.
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one() == HEAD
    engine.dispose()
