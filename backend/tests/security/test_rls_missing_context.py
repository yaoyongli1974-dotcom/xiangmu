"""RLS: missing app.tenant_id yields zero rows and blocks writes."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.security


def test_missing_context_reads_zero_rows(client, tenant_a, runtime_engine):
    client.post(
        "/api/v1/projects", json={"code": "P-1", "name": "P"}, headers=tenant_a["headers"]
    )
    with runtime_engine.connect() as connection:
        assert (
            connection.execute(
                text("SELECT nullif(current_setting('app.tenant_id', true), '')")
            ).scalar_one()
            is None
        )
        assert connection.execute(text("SELECT count(*) FROM projects")).scalar_one() == 0
        assert connection.execute(text("SELECT count(*) FROM tenants")).scalar_one() == 0
        assert (
            connection.execute(text("SELECT count(*) FROM tenant_memberships")).scalar_one()
            == 0
        )
        assert connection.execute(text("SELECT count(*) FROM audit_events")).scalar_one() == 0
        connection.rollback()


def test_missing_context_insert_is_rejected(runtime_engine, tenant_a):
    with runtime_engine.connect() as connection:
        with pytest.raises(DBAPIError) as excinfo:
            connection.execute(
                text(
                    "INSERT INTO projects (tenant_id, code, name) "
                    "VALUES (:t, 'NOCTX', 'No Context')"
                ),
                {"t": tenant_a["tenant_id"]},
            )
        assert getattr(excinfo.value.orig, "sqlstate", None) == "42501"
        connection.rollback()


def test_empty_string_context_is_rejected(runtime_engine, tenant_a):
    with runtime_engine.connect() as connection:
        connection.execute(text("SELECT set_config('app.tenant_id', '', true)"))
        assert connection.execute(text("SELECT count(*) FROM projects")).scalar_one() == 0
        with pytest.raises(DBAPIError):
            connection.execute(
                text(
                    "INSERT INTO organizations (tenant_id, code, name, path) "
                    "VALUES (:t, 'X', 'X', 'X')"
                ),
                {"t": tenant_a["tenant_id"]},
            )
        connection.rollback()
