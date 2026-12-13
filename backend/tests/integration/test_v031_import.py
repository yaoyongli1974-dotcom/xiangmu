"""Integration: v0.3.1 bulk import atomicity, caps, dedupe, and diagnostics."""

from __future__ import annotations

import pytest
from helpers import create_project
from sqlalchemy import text

from app.modules.equipment.service import MAX_IMPORT_ROWS

pytestmark = pytest.mark.integration


def _system(client, headers, pid, code, name):
    resp = client.post(f"/api/v1/projects/{pid}/systems", json={"code": code, "name": name},
                       headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _import_eq(client, headers, pid, rows):
    return client.post(f"/api/v1/projects/{pid}/equipment/import", json=rows, headers=headers)


def _import_pt(client, headers, pid, rows):
    return client.post(f"/api/v1/projects/{pid}/points/import", json=rows, headers=headers)


def _count(admin_engine, table, tenant_id):
    with admin_engine.connect() as conn:
        return conn.execute(
            text(f"SELECT count(*) FROM {table} WHERE tenant_id = :t"), {"t": tenant_id}
        ).scalar_one()


def test_empty_batch_ok(client, tenant_a):
    p = create_project(client, tenant_a["headers"], code="IMP-EMPTY")
    resp = _import_eq(client, tenant_a["headers"], p["id"], [])
    assert resp.status_code == 200, resp.text
    assert resp.json()["imported"] == 0


def test_max_legal_batch(client, tenant_a):
    p = create_project(client, tenant_a["headers"], code="IMP-MAX")
    rows = [{"code": f"E{i}", "name": f"设备{i}"} for i in range(MAX_IMPORT_ROWS)]
    resp = _import_eq(client, tenant_a["headers"], p["id"], rows)
    assert resp.status_code == 200, resp.text
    assert resp.json()["imported"] == MAX_IMPORT_ROWS


def test_over_limit_batch_rejected(client, tenant_a, admin_engine):
    p = create_project(client, tenant_a["headers"], code="IMP-OVER")
    rows = [{"code": f"E{i}", "name": f"设备{i}"} for i in range(MAX_IMPORT_ROWS + 1)]
    resp = _import_eq(client, tenant_a["headers"], p["id"], rows)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["imported"] == 0
    assert body["rolled_back"] is True
    assert any("too many rows" in e for e in body["errors"])
    assert _count(admin_engine, "equipment", tenant_a["tenant_id"]) == 0


def test_duplicate_within_batch(client, tenant_a, admin_engine):
    p = create_project(client, tenant_a["headers"], code="IMP-DUPB")
    resp = _import_eq(client, tenant_a["headers"], p["id"], [
        {"code": "D1", "name": "a"},
        {"code": "D1", "name": "b"},
    ])
    body = resp.json()
    assert body["imported"] == 0
    assert body["rolled_back"] is True
    assert any("duplicate code" in e for e in body["errors"])
    assert _count(admin_engine, "equipment", tenant_a["tenant_id"]) == 0


def test_duplicate_existing_in_db(client, tenant_a):
    p = create_project(client, tenant_a["headers"], code="IMP-DUPDB")
    assert (
        _import_eq(client, tenant_a["headers"], p["id"], [{"code": "X1", "name": "a"}])
        .json()["imported"]
        == 1
    )
    resp = _import_eq(client, tenant_a["headers"], p["id"], [{"code": "X1", "name": "b"}])
    body = resp.json()
    assert body["imported"] == 0
    assert any("already exists" in e for e in body["errors"])


def test_invalid_system_reference(client, tenant_a, admin_engine):
    p = create_project(client, tenant_a["headers"], code="IMP-BADSYS")
    resp = _import_eq(client, tenant_a["headers"], p["id"], [
        {"code": "Y1", "name": "a", "system_code": "NOPE"},
    ])
    body = resp.json()
    assert body["imported"] == 0
    assert body["error_details"][0]["type"] == "invalid_reference"
    assert body["error_details"][0]["field"] == "system_code"
    assert _count(admin_engine, "equipment", tenant_a["tenant_id"]) == 0


def test_full_rollback_mixed_batch(client, tenant_a, admin_engine):
    p = create_project(client, tenant_a["headers"], code="IMP-ROLL")
    _system(client, tenant_a["headers"], p["id"], "SYSZ", "系统")
    resp = _import_eq(client, tenant_a["headers"], p["id"], [
        {"code": "OK1", "name": "good", "system_code": "SYSZ"},
        {"code": "BAD1", "name": "bad", "system_code": "MISSING"},
    ])
    body = resp.json()
    assert body["imported"] == 0
    assert body["rolled_back"] is True
    assert _count(admin_engine, "equipment", tenant_a["tenant_id"]) == 0


def test_points_import_structured_errors(client, tenant_a):
    p = create_project(client, tenant_a["headers"], code="IMP-PTD")
    resp = _import_pt(client, tenant_a["headers"], p["id"], [
        {"code": "P1", "name": "a"},
        {"code": "P1", "name": "b"},
    ])
    body = resp.json()
    assert body["imported"] == 0
    detail = body["error_details"][0]
    assert detail["row"] == 2
    assert detail["type"] == "duplicate_in_batch"
    assert body["failed"] == 2
