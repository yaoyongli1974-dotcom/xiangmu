"""RLS: tenant A cannot read tenant B rows, even on a reused connection."""

from __future__ import annotations

import pytest
from helpers import create_project, set_tenant_context
from sqlalchemy import text

pytestmark = pytest.mark.security


def test_project_rows_are_isolated_by_tenant(client, tenant_a, tenant_b, runtime_engine):
    create_project(client, tenant_a["headers"], code="A-P1", name="Alpha Project")
    create_project(client, tenant_b["headers"], code="B-P1", name="Beta Project")

    with runtime_engine.connect() as connection:
        set_tenant_context(connection, tenant_a["tenant_id"], tenant_a["user_id"])
        rows = connection.execute(text("SELECT tenant_id::text, code FROM projects")).all()
        assert [(row[0], row[1]) for row in rows] == [
            (tenant_a["tenant_id"], "A-P1")
        ]

        # Same transaction/connection, switch tenant: no residual A rows.
        set_tenant_context(connection, tenant_b["tenant_id"], tenant_b["user_id"])
        rows = connection.execute(text("SELECT tenant_id::text, code FROM projects")).all()
        assert [(row[0], row[1]) for row in rows] == [
            (tenant_b["tenant_id"], "B-P1")
        ]
        connection.rollback()

        assert (
            connection.execute(text("SELECT count(*) FROM projects")).scalar_one() == 0
        )


def test_tenant_list_is_limited_to_the_caller(client, tenant_a, tenant_b, runtime_engine):
    with runtime_engine.connect() as connection:
        connection.execute(
            text("SELECT set_config('app.user_id', :value, true)"),
            {"value": tenant_a["user_id"]},
        )
        ids = [
            row[0]
            for row in connection.execute(text("SELECT id::text FROM tenants")).all()
        ]
        assert ids == [tenant_a["tenant_id"]]
        connection.rollback()

        connection.execute(
            text("SELECT set_config('app.user_id', :value, true)"),
            {"value": tenant_b["user_id"]},
        )
        ids = [
            row[0]
            for row in connection.execute(text("SELECT id::text FROM tenants")).all()
        ]
        assert ids == [tenant_b["tenant_id"]]
        connection.rollback()


def test_memberships_are_isolated(client, tenant_a, tenant_b, runtime_engine):
    with runtime_engine.connect() as connection:
        set_tenant_context(connection, tenant_a["tenant_id"], tenant_a["user_id"])
        rows = connection.execute(
            text("SELECT tenant_id::text FROM tenant_memberships")
        ).all()
        assert {row[0] for row in rows} == {tenant_a["tenant_id"]}
        connection.rollback()


def test_organizations_and_audit_are_isolated(client, tenant_a, tenant_b, runtime_engine):
    client.post(
        "/api/v1/organizations",
        json={"code": "HQ", "name": "HQ"},
        headers=tenant_a["headers"],
    )
    client.post(
        "/api/v1/organizations",
        json={"code": "HQ", "name": "HQ"},
        headers=tenant_b["headers"],
    )

    with runtime_engine.connect() as connection:
        set_tenant_context(connection, tenant_a["tenant_id"], tenant_a["user_id"])
        codes = [
            row[0]
            for row in connection.execute(text("SELECT code FROM organizations")).all()
        ]
        assert codes == ["HQ"]
        audit_tenants = {
            row[0]
            for row in connection.execute(
                text("SELECT tenant_id::text FROM audit_events")
            ).all()
        }
        assert audit_tenants == {tenant_a["tenant_id"]}
        connection.rollback()
