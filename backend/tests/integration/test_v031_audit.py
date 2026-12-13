"""Integration: v0.3.1 audit traceability for engineering objects."""

from __future__ import annotations

import pytest
from helpers import create_project
from sqlalchemy import text

from app.modules.audit.diff import build_diff, is_sensitive

pytestmark = pytest.mark.integration


def _audit_meta(admin_engine, resource_id):
    with admin_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT action, result, metadata FROM audit_events "
                "WHERE resource_id = :r ORDER BY occurred_at"
            ),
            {"r": resource_id},
        ).mappings().all()
    return [dict(r) for r in rows]


def test_build_diff_only_changed_fields():
    before = {"name": "a", "quantity": 1, "status": "planned"}
    after = {"name": "b", "quantity": 1, "status": "planned"}
    changed, b, a = build_diff(before, after)
    assert changed == ["name"]
    assert b == {"name": "a"}
    assert a == {"name": "b"}


def test_sensitive_field_redaction():
    assert is_sensitive("password")
    assert is_sensitive("access_token")
    assert is_sensitive("file_signature")
    changed, b, a = build_diff({"password": "secret"}, {"password": "newsecret"})
    assert changed == ["password"]
    assert b == {"password": "***redacted***"}
    assert a == {"password": "***redacted***"}


def test_equipment_update_audit_diff(client, tenant_a, admin_engine):
    p = create_project(client, tenant_a["headers"], code="AUD-EQ")
    eq = client.post(f"/api/v1/projects/{p['id']}/equipment",
                     json={"code": "E1", "name": "原名", "quantity": 2},
                     headers=tenant_a["headers"]).json()
    client.patch(f"/api/v1/equipment/{eq['id']}", json={"name": "新名"},
                 headers=tenant_a["headers"])

    events = _audit_meta(admin_engine, eq["id"])
    updates = [e for e in events if e["action"] == "equipment.update"]
    assert len(updates) == 1
    meta = updates[0]["metadata"]
    assert meta["changed_fields"] == ["name"]
    assert meta["before"] == {"name": "原名"}
    assert meta["after"] == {"name": "新名"}


def test_noop_update_audit_has_empty_diff(client, tenant_a, admin_engine):
    p = create_project(client, tenant_a["headers"], code="AUD-NOOP")
    eq = client.post(f"/api/v1/projects/{p['id']}/equipment",
                     json={"code": "E1", "name": "same"}, headers=tenant_a["headers"]).json()
    client.patch(f"/api/v1/equipment/{eq['id']}", json={"name": "same"},
                 headers=tenant_a["headers"])
    updates = [e for e in _audit_meta(admin_engine, eq["id"]) if e["action"] == "equipment.update"]
    assert updates[0]["metadata"]["changed_fields"] == []


def test_status_change_audit(client, tenant_a, admin_engine):
    p = create_project(client, tenant_a["headers"], code="AUD-SM")
    pt = client.post(f"/api/v1/projects/{p['id']}/points",
                     json={"code": "P1", "name": "点位"}, headers=tenant_a["headers"]).json()
    client.post(f"/api/v1/points/{pt['id']}/transitions", json={"to_status": "in_progress"},
                headers=tenant_a["headers"])
    changes = [e for e in _audit_meta(admin_engine, pt["id"])
               if e["action"] == "point.status.change"]
    assert len(changes) == 1
    assert changes[0]["metadata"]["from"] == "open"
    assert changes[0]["metadata"]["to"] == "in_progress"


def test_failed_transaction_no_success_audit(client, tenant_a, admin_engine):
    p = create_project(client, tenant_a["headers"], code="AUD-FAIL")
    eq = client.post(f"/api/v1/projects/{p['id']}/equipment",
                     json={"code": "E1", "name": "x"}, headers=tenant_a["headers"]).json()
    # Illegal transition should not leave a status.change success audit.
    client.post(f"/api/v1/equipment/{eq['id']}/transitions", json={"to_status": "accepted"},
                headers=tenant_a["headers"])
    client.post(f"/api/v1/equipment/{eq['id']}/transitions", json={"to_status": "planned"},
                headers=tenant_a["headers"])
    changes = [e for e in _audit_meta(admin_engine, eq["id"])
               if e["action"] == "equipment.status.change"]
    assert len(changes) == 1


def test_import_audit_records_batch(client, tenant_a, admin_engine):
    p = create_project(client, tenant_a["headers"], code="AUD-IMP")
    resp = client.post(f"/api/v1/projects/{p['id']}/equipment/import",
                       json=[{"code": "E1", "name": "a"}, {"code": "E2", "name": "b"}],
                       headers=tenant_a["headers"]).json()
    batch_id = resp["batch_id"]
    with admin_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT metadata FROM audit_events "
                "WHERE action='equipment.import' AND resource_id=:r"
            ),
            {"r": p["id"]},
        ).mappings().one()
    meta = row["metadata"]
    assert meta["batch_id"] == batch_id
    assert meta["row_count"] == 2
    assert meta["imported"] == 2
    assert meta["rolled_back"] is False


def test_audit_cross_tenant_isolated(client, tenant_a, tenant_b):
    p = create_project(client, tenant_a["headers"], code="AUD-XT")
    eq = client.post(f"/api/v1/projects/{p['id']}/equipment",
                     json={"code": "E1", "name": "x"}, headers=tenant_a["headers"]).json()
    # Tenant B must not see tenant A's audit events through the audit API.
    resp = client.get("/api/v1/audit/events", params={"resource_id": eq["id"]},
                      headers=tenant_b["headers"])
    if resp.status_code == 200:
        items = resp.json().get("items", resp.json() if isinstance(resp.json(), list) else [])
        assert all(item.get("resource_id") != eq["id"] for item in items)
