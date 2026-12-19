"""DB: v0.10.0 -> v0.11.0 upgrade drill (alerts, permissions, effective_at backfill)."""

from __future__ import annotations

import uuid

import pytest
from conftest import ADMIN_MAINT_URL, make_alembic_config
from sqlalchemy import create_engine, text

from alembic import command

pytestmark = pytest.mark.db

HEAD = "0025_v0111_alert_sched_sec"
PREV = "0020_v010_business_tables"


@pytest.fixture
def drill_database():
    name = f"xiangmu_mig_v011_{uuid.uuid4().hex[:10]}"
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


def test_v011_upgrade_backfills_effective_at_and_downgrade_is_reversible(drill_database) -> None:
    config = make_alembic_config(drill_database)
    command.upgrade(config, PREV)
    engine = create_engine(drill_database, future=True)

    with engine.begin() as conn:
        tenant_id = conn.execute(
            text("INSERT INTO tenants (code, name) VALUES ('drill11', '演练 0.11.0') RETURNING id")
        ).scalar_one()
        project_id = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'P-11', 'v0.11.0 演练项目', 'active') RETURNING id"
            ),
            {"t": tenant_id},
        ).scalar_one()
        supplier_id = conn.execute(
            text(
                "INSERT INTO business_partners (id, tenant_id, partner_no, name, "
                "partner_category, status) VALUES (gen_random_uuid(), :t, 'S-11', "
                "'供应商', 'supplier', 'active') RETURNING id"
            ),
            {"t": tenant_id},
        ).scalar_one()
        order_id = conn.execute(
            text(
                "INSERT INTO purchase_orders (id, tenant_id, project_id, order_no, "
                "supplier_partner_id, order_amount, status, change_version) "
                "VALUES (gen_random_uuid(), :t, :p, 'PO-11', :s, '100.00', "
                "'approved', 0) RETURNING id"
            ),
            {"t": tenant_id, "p": project_id, "s": supplier_id},
        ).scalar_one()
        approved_change = conn.execute(
            text(
                "INSERT INTO purchase_order_changes (id, tenant_id, project_id, "
                "order_id, change_no, reason, amount_delta, status, submitted_at, "
                "reviewed_at) VALUES (gen_random_uuid(), :t, :p, :o, 'CH-A', '增项', "
                "'10.00', 'approved', now() - interval '2 day', "
                "now() - interval '1 day') RETURNING id"
            ),
            {"t": tenant_id, "p": project_id, "o": order_id},
        ).scalar_one()
        draft_change = conn.execute(
            text(
                "INSERT INTO purchase_order_changes (id, tenant_id, project_id, "
                "order_id, change_no, reason, amount_delta, status) VALUES "
                "(gen_random_uuid(), :t, :p, :o, 'CH-D', '草稿', '5.00', "
                "'draft') RETURNING id"
            ),
            {"t": tenant_id, "p": project_id, "o": order_id},
        ).scalar_one()

    command.upgrade(config, HEAD)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD
        approved_effective = conn.execute(
            text("SELECT effective_at, reviewed_at FROM purchase_order_changes WHERE id = :id"),
            {"id": approved_change},
        ).one()
        assert approved_effective.effective_at == approved_effective.reviewed_at
        draft_effective = conn.execute(
            text("SELECT effective_at FROM purchase_order_changes WHERE id = :id"),
            {"id": draft_change},
        ).scalar_one()
        assert draft_effective is None
        perm_count = conn.execute(
            text(
                "SELECT count(*) FROM permissions WHERE code IN "
                "('business.alert.read','business.alert.manage','business.cashflow.read')"
            )
        ).scalar_one()
        assert perm_count == 3
        rules = conn.execute(
            text("SELECT count(*) FROM business_alert_rules WHERE tenant_id IS NULL")
        ).scalar_one()
        assert rules == 11
        fn = conn.execute(
            text("SELECT count(*) FROM pg_proc WHERE proname = 'app_list_active_tenants'")
        ).scalar_one()
        assert fn == 1
        grant = conn.execute(
            text(
                "SELECT has_function_privilege("
                "'app_runtime', 'app_list_active_tenants()', 'EXECUTE')"
            )
        ).scalar_one()
        assert grant is True
        policy = conn.execute(
            text(
                "SELECT count(*) FROM pg_policies WHERE tablename = 'tenants' "
                "AND policyname = 'p_tenants_scheduler_lookup'"
            )
        ).scalar_one()
        assert policy == 1
        fn_meta = conn.execute(
            text(
                "SELECT pg_get_userbyid(proowner), proconfig, prosrc "
                "FROM pg_proc WHERE proname = 'app_list_active_tenants'"
            )
        ).one()
        assert fn_meta[0] == "migration_owner"
        assert fn_meta[1] == ["search_path=pg_catalog"]
        assert "public.tenants" in fn_meta[2]
        assert (
            conn.execute(
                text(
                    "SELECT has_function_privilege("
                    "'public', 'public.app_list_active_tenants()', 'EXECUTE')"
                )
            ).scalar_one()
            is False
        )

    # downgrade back to 0020 and re-upgrade to verify reversibility
    command.downgrade(config, PREV)
    with engine.connect() as conn:
        cols = conn.execute(
            text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'purchase_order_changes' AND column_name = 'effective_at'"
            )
        ).all()
        assert cols == []
        tables = conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_name IN ('business_alert_rules',"
                "'business_alert_instances','business_alert_events')"
            )
        ).all()
        assert tables == []
        fn = conn.execute(
            text("SELECT count(*) FROM pg_proc WHERE proname = 'app_list_active_tenants'")
        ).scalar_one()
        assert fn == 0
        policy = conn.execute(
            text(
                "SELECT count(*) FROM pg_policies WHERE tablename = 'tenants' "
                "AND policyname = 'p_tenants_scheduler_lookup'"
            )
        ).scalar_one()
        assert policy == 0
    command.upgrade(config, HEAD)
    engine.dispose()


def test_v0111_scheduler_security_migration_0024_to_0025_drill(drill_database) -> None:
    """0024 -> 0025 hardening is linear and downgrade keeps least-privilege ACLs."""
    config = make_alembic_config(drill_database)
    engine = create_engine(drill_database, future=True)
    try:
        command.upgrade(config, "0024_v0111_alert_scheduler")
        with engine.connect() as conn:
            old_meta = conn.execute(
                text(
                    "SELECT pg_get_userbyid(proowner), proconfig, prosrc "
                    "FROM pg_proc WHERE proname = 'app_list_active_tenants'"
                )
            ).one()
            assert old_meta[0] in {"postgres", "migration_owner"}
            assert old_meta[1] == ["search_path=public, pg_temp"]
            assert hasattr(old_meta[2], "strip")

        command.upgrade(config, HEAD)
        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD
            )
            new_meta = conn.execute(
                text(
                    "SELECT pg_get_userbyid(proowner), proconfig, prosrc "
                    "FROM pg_proc WHERE proname = 'app_list_active_tenants'"
                )
            ).one()
            assert new_meta[0] == "migration_owner"
            assert new_meta[1] == ["search_path=pg_catalog"]
            assert "public.tenants" in new_meta[2]
            assert (
                conn.execute(
                    text(
                        "SELECT has_function_privilege("
                        "'public', 'public.app_list_active_tenants()', 'EXECUTE')"
                    )
                ).scalar_one()
                is False
            )
            assert (
                conn.execute(
                    text(
                        "SELECT has_function_privilege("
                        "'app_runtime', 'public.app_list_active_tenants()', 'EXECUTE')"
                    )
                ).scalar_one()
                is True
            )

        command.downgrade(config, "0024_v0111_alert_scheduler")
        with engine.connect() as conn:
            back_meta = conn.execute(
                text(
                    "SELECT pg_get_userbyid(proowner), proconfig "
                    "FROM pg_proc WHERE proname = 'app_list_active_tenants'"
                )
            ).one()
            assert back_meta[0] == "migration_owner"
            assert back_meta[1] == ["search_path=public, pg_temp"]
            assert (
                conn.execute(
                    text(
                        "SELECT has_function_privilege("
                        "'public', 'public.app_list_active_tenants()', 'EXECUTE')"
                    )
                ).scalar_one()
                is False
            )
            assert (
                conn.execute(
                    text(
                        "SELECT has_function_privilege("
                        "'app_runtime', 'public.app_list_active_tenants()', 'EXECUTE')"
                    )
                ).scalar_one()
                is True
            )
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM pg_policies WHERE tablename = 'tenants' "
                        "AND policyname = 'p_tenants_scheduler_lookup'"
                    )
                ).scalar_one()
                == 1
            )

        command.upgrade(config, HEAD)
        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD
            )
            final_meta = conn.execute(
                text(
                    "SELECT proconfig, prosrc FROM pg_proc "
                    "WHERE proname = 'app_list_active_tenants'"
                )
            ).one()
            assert final_meta[0] == ["search_path=pg_catalog"]
            assert "public.tenants" in final_meta[1]
    finally:
        engine.dispose()
