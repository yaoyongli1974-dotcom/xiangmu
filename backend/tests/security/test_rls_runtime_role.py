"""RLS: the runtime role is unprivileged, non-owner and cannot bypass RLS."""

from __future__ import annotations

import pytest
from helpers import set_tenant_context
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.security

TENANT_TABLES = (
    "tenant_memberships",
    "sessions",
    "organizations",
    "projects",
    "project_memberships",
    "roles",
    "audit_events",
    "file_objects",
    # v0.9.0 business tables (verified in detail by test_v091_rls_runtime_evidence.py).
    "contracts",
    "contract_versions",
    "contract_changes",
    "payment_plans",
    "payment_receipts",
    "cost_categories",
    "project_cost_records",
    "cost_record_history",
)


def test_runtime_role_is_not_superuser_or_bypassrls(runtime_engine):
    with runtime_engine.connect() as connection:
        role = connection.execute(
            text(
                "SELECT current_user, rolsuper, rolbypassrls, rolcreatedb, rolcreaterole "
                "FROM pg_roles WHERE rolname = current_user"
            )
        ).one()
        assert role[0] == "app_runtime"
        assert role[1] is False
        assert role[2] is False
        assert role[3] is False
        assert role[4] is False


def test_runtime_role_does_not_own_tables_and_rls_is_forced(runtime_engine):
    with runtime_engine.connect() as connection:
        for table in TENANT_TABLES:
            row = connection.execute(
                text(
                    "SELECT relrowsecurity, relforcerowsecurity, "
                    "pg_get_userbyid(relowner) FROM pg_class WHERE relname = :table"
                ),
                {"table": table},
            ).one()
            assert row[0] is True, table
            assert row[1] is True, table
            assert row[2] != "app_runtime", table
        tenants = connection.execute(
            text(
                "SELECT relrowsecurity, relforcerowsecurity, pg_get_userbyid(relowner) "
                "FROM pg_class WHERE relname = 'tenants'"
            )
        ).one()
        assert tenants[0] is True and tenants[1] is True
        assert tenants[2] != "app_runtime"


def test_runtime_role_cannot_update_or_delete_audit(runtime_engine, tenant_a):
    with runtime_engine.connect() as connection:
        set_tenant_context(connection, tenant_a["tenant_id"], tenant_a["user_id"])
        for statement in (
            "UPDATE audit_events SET reason = 'tampered'",
            "DELETE FROM audit_events",
            "TRUNCATE audit_events",
        ):
            with pytest.raises(DBAPIError) as excinfo:
                connection.execute(text(statement))
            assert getattr(excinfo.value.orig, "sqlstate", None) == "42501"
            connection.rollback()


def test_audit_insert_requires_context(runtime_engine, tenant_a):
    with runtime_engine.connect() as connection:
        with pytest.raises(DBAPIError):
            connection.execute(
                text(
                    "INSERT INTO audit_events (tenant_id, action, resource_type) "
                    "VALUES (:t, 'test', 'test')"
                ),
                {"t": tenant_a["tenant_id"]},
            )
        connection.rollback()

        set_tenant_context(connection, tenant_a["tenant_id"], tenant_a["user_id"])
        connection.execute(
            text(
                "INSERT INTO audit_events (tenant_id, action, resource_type) "
                "VALUES (:t, 'test', 'test')"
            ),
            {"t": tenant_a["tenant_id"]},
        )
        connection.rollback()


def test_runtime_role_cannot_truncate_business_tables(runtime_engine):
    with runtime_engine.connect() as connection:
        with pytest.raises(DBAPIError) as excinfo:
            connection.execute(text("TRUNCATE projects"))
        assert getattr(excinfo.value.orig, "sqlstate", None) == "42501"
        connection.rollback()
