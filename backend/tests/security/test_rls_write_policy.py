"""RLS: write policies block cross-tenant inserts/updates/deletes."""

from __future__ import annotations

import pytest
from helpers import create_project, set_tenant_context
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.security


def _assert_rls_violation(excinfo) -> None:
    assert getattr(excinfo.value.orig, "sqlstate", None) == "42501"


def test_cross_tenant_insert_is_rejected(client, tenant_a, tenant_b, runtime_engine):
    create_project(client, tenant_b["headers"], code="B-P1")

    with runtime_engine.connect() as connection:
        set_tenant_context(connection, tenant_a["tenant_id"], tenant_a["user_id"])
        with pytest.raises(DBAPIError) as excinfo:
            connection.execute(
                text(
                    "INSERT INTO projects (tenant_id, code, name) "
                    "VALUES (:tenant_id, 'SMUGGLED', 'Nope')"
                ),
                {"tenant_id": tenant_b["tenant_id"]},
            )
        _assert_rls_violation(excinfo)
        connection.rollback()


def test_cross_tenant_update_and_delete_affect_zero_rows(
    client, tenant_a, tenant_b, runtime_engine
):
    project_b = create_project(client, tenant_b["headers"], code="B-P1")

    with runtime_engine.connect() as connection:
        set_tenant_context(connection, tenant_a["tenant_id"], tenant_a["user_id"])
        updated = connection.execute(
            text("UPDATE projects SET name = 'Hijacked' WHERE id = :id"),
            {"id": project_b["id"]},
        )
        assert updated.rowcount == 0
        deleted = connection.execute(
            text("DELETE FROM projects WHERE id = :id"), {"id": project_b["id"]}
        )
        assert deleted.rowcount == 0
        connection.rollback()


def test_tenant_id_is_immutable(client, tenant_a, tenant_b, runtime_engine):
    project_a = create_project(client, tenant_a["headers"], code="A-P1")

    with runtime_engine.connect() as connection:
        set_tenant_context(connection, tenant_a["tenant_id"], tenant_a["user_id"])
        with pytest.raises(DBAPIError) as excinfo:
            connection.execute(
                text("UPDATE projects SET tenant_id = :tenant_id WHERE id = :id"),
                {"tenant_id": tenant_b["tenant_id"], "id": project_a["id"]},
            )
        _assert_rls_violation(excinfo)
        connection.rollback()


def test_cross_tenant_membership_insert_rejected(client, tenant_a, tenant_b, runtime_engine):
    with runtime_engine.connect() as connection:
        set_tenant_context(connection, tenant_a["tenant_id"], tenant_a["user_id"])
        with pytest.raises(DBAPIError) as excinfo:
            connection.execute(
                text(
                    "INSERT INTO tenant_memberships (tenant_id, user_id, status) "
                    "VALUES (:tenant_id, :user_id, 'active')"
                ),
                {
                    "tenant_id": tenant_b["tenant_id"],
                    "user_id": tenant_a["user_id"],
                },
            )
        _assert_rls_violation(excinfo)
        connection.rollback()
