"""Integration: audit writes participate in the business transaction."""

from __future__ import annotations

import pytest
from helpers import create_project
from sqlalchemy import text

import app.modules.project.service as project_service

pytestmark = pytest.mark.integration


def test_audit_is_written_in_the_same_transaction(client, tenant_a, admin_engine):
    project = create_project(client, tenant_a["headers"], code="TX-1")

    audit = client.get(
        "/api/v1/audit",
        headers=tenant_a["headers"],
        params={"action": "project.create", "resource_id": project["id"]},
    )
    assert audit.status_code == 200
    assert audit.json()["total"] == 1

    with admin_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT action, result, tenant_id::text FROM audit_events "
                "WHERE resource_id = :resource_id"
            ),
            {"resource_id": project["id"]},
        ).one()
    assert row[0] == "project.create"
    assert row[1] == "success"
    assert row[2] == tenant_a["tenant_id"]


def test_audit_failure_rolls_back_business_change(
    client_no_raise, tenant_a, admin_engine, monkeypatch
):
    def boom(*args, **kwargs):
        raise RuntimeError("audit store unavailable")

    monkeypatch.setattr(project_service, "record_audit", boom)

    response = client_no_raise.post(
        "/api/v1/projects",
        json={"code": "FAIL-AUDIT", "name": "Must Roll Back"},
        headers=tenant_a["headers"],
    )
    assert response.status_code == 500

    with admin_engine.connect() as connection:
        count = connection.execute(
            text("SELECT count(*) FROM projects WHERE code = 'FAIL-AUDIT'")
        ).scalar_one()
        assert count == 0
        audit_count = connection.execute(
            text(
                "SELECT count(*) FROM audit_events "
                "WHERE action = 'project.create' AND tenant_id = :tenant_id"
            ),
            {"tenant_id": tenant_a["tenant_id"]},
        ).scalar_one()
        assert audit_count == 0
