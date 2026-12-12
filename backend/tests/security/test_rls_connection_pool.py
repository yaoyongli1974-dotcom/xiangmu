"""RLS: pooled connections must not leak tenant context between checkouts."""

from __future__ import annotations

import pytest
from helpers import RUNTIME_TEST_URL, create_project, set_tenant_context
from sqlalchemy import create_engine, event, text

from app.core.db import _reset_on_checkin

pytestmark = pytest.mark.security


@pytest.fixture
def single_connection_engine():
    engine = create_engine(
        RUNTIME_TEST_URL, pool_size=1, max_overflow=0, future=True
    )
    event.listen(engine, "checkin", _reset_on_checkin)
    yield engine
    engine.dispose()


def test_pool_reuse_never_leaks_tenant_context(
    client, tenant_a, tenant_b, single_connection_engine
):
    create_project(client, tenant_a["headers"], code="A-P1")
    create_project(client, tenant_b["headers"], code="B-P1")

    connection = single_connection_engine.connect()
    backend_pid = connection.execute(text("SELECT pg_backend_pid()")).scalar_one()
    set_tenant_context(connection, tenant_a["tenant_id"], tenant_a["user_id"])
    codes = [
        row[0] for row in connection.execute(text("SELECT code FROM projects")).all()
    ]
    assert codes == ["A-P1"]
    connection.close()

    second = single_connection_engine.connect()
    assert second.execute(text("SELECT pg_backend_pid()")).scalar_one() == backend_pid
    # checkin listener ran rollback + RESET ALL, so there is no context at all.
    assert second.execute(text("SELECT count(*) FROM projects")).scalar_one() == 0
    assert (
        second.execute(
            text("SELECT nullif(current_setting('app.tenant_id', true), '')")
        ).scalar_one()
        is None
    )

    set_tenant_context(second, tenant_b["tenant_id"], tenant_b["user_id"])
    codes = [row[0] for row in second.execute(text("SELECT code FROM projects")).all()]
    assert codes == ["B-P1"]
    second.close()


def test_uncommitted_writes_are_rolled_back_on_checkin(
    client, tenant_a, admin_engine, single_connection_engine
):
    connection = single_connection_engine.connect()
    set_tenant_context(connection, tenant_a["tenant_id"], tenant_a["user_id"])
    connection.execute(
        text("INSERT INTO projects (tenant_id, code, name) VALUES (:t, 'EPHEMERAL', 'X')"),
        {"t": tenant_a["tenant_id"]},
    )
    connection.close()

    with admin_engine.connect() as admin:
        count = admin.execute(
            text("SELECT count(*) FROM projects WHERE code = 'EPHEMERAL'")
        ).scalar_one()
    assert count == 0
