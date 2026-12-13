"""Integration: v0.3.1 cross-project / cross-tenant association integrity.

Project A may not reference project B's systems/tasks/points, even within the
same tenant. Both the service layer (clear business error) and the DB composite
FKs enforce it; no illegal row may be persisted.
"""

from __future__ import annotations

import pytest
from helpers import create_project
from sqlalchemy import text

pytestmark = pytest.mark.integration


def _system(client, headers, pid, code, name):
    resp = client.post(f"/api/v1/projects/{pid}/systems", json={"code": code, "name": name},
                       headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _task(client, headers, pid, code, name):
    resp = client.post(f"/api/v1/projects/{pid}/tasks",
                       json={"code": code, "name": name}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _count_rows(admin_engine, table: str, where: str, params: dict) -> int:
    with admin_engine.connect() as conn:
        return conn.execute(
            text(f"SELECT count(*) FROM {table} WHERE {where}"), params
        ).scalar_one()


def test_equipment_cannot_reference_other_project_system(client, tenant_a, admin_engine):
    pa = create_project(client, tenant_a["headers"], code="A-EQ")
    pb = create_project(client, tenant_a["headers"], code="B-EQ")
    sys_b = _system(client, tenant_a["headers"], pb["id"], "SYSB", "B系统")

    resp = client.post(
        f"/api/v1/projects/{pa['id']}/equipment",
        json={"code": "X1", "name": "设备", "system_id": sys_b["id"]},
        headers=tenant_a["headers"],
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "system_project_mismatch"
    assert _count_rows(
        admin_engine, "equipment", "tenant_id = :t", {"t": tenant_a["tenant_id"]}
    ) == 0


def test_point_cannot_reference_other_project_system(client, tenant_a, admin_engine):
    pa = create_project(client, tenant_a["headers"], code="A-PT")
    pb = create_project(client, tenant_a["headers"], code="B-PT")
    sys_b = _system(client, tenant_a["headers"], pb["id"], "SYSB2", "B系统")

    resp = client.post(
        f"/api/v1/projects/{pa['id']}/points",
        json={"code": "P1", "name": "点位", "system_id": sys_b["id"]},
        headers=tenant_a["headers"],
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "system_project_mismatch"


def test_update_equipment_to_foreign_system_rejected(client, tenant_a):
    pa = create_project(client, tenant_a["headers"], code="A-UP")
    pb = create_project(client, tenant_a["headers"], code="B-UP")
    sys_b = _system(client, tenant_a["headers"], pb["id"], "SYSB3", "B系统")
    eq = client.post(f"/api/v1/projects/{pa['id']}/equipment",
                     json={"code": "E1", "name": "设备"}, headers=tenant_a["headers"]).json()

    resp = client.patch(f"/api/v1/equipment/{eq['id']}",
                        json={"system_id": sys_b["id"]}, headers=tenant_a["headers"])
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "system_project_mismatch"


def test_update_point_to_foreign_system_rejected(client, tenant_a):
    pa = create_project(client, tenant_a["headers"], code="A-UPP")
    pb = create_project(client, tenant_a["headers"], code="B-UPP")
    sys_b = _system(client, tenant_a["headers"], pb["id"], "SYSB4", "B系统")
    pt = client.post(f"/api/v1/projects/{pa['id']}/points",
                     json={"code": "P1", "name": "点位"}, headers=tenant_a["headers"]).json()

    resp = client.patch(f"/api/v1/points/{pt['id']}",
                        json={"system_id": sys_b["id"]}, headers=tenant_a["headers"])
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "system_project_mismatch"


def test_equipment_system_can_be_cleared(client, tenant_a):
    pa = create_project(client, tenant_a["headers"], code="A-CLR")
    sys_a = _system(client, tenant_a["headers"], pa["id"], "SYSA", "A系统")
    eq = client.post(f"/api/v1/projects/{pa['id']}/equipment",
                     json={"code": "E1", "name": "设备", "system_id": sys_a["id"]},
                     headers=tenant_a["headers"]).json()
    assert eq["system_id"] == sys_a["id"]

    resp = client.patch(f"/api/v1/equipment/{eq['id']}",
                        json={"system_id": None}, headers=tenant_a["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["system_id"] is None


def test_construction_record_cannot_reference_other_project_task(client, tenant_a, admin_engine):
    pa = create_project(client, tenant_a["headers"], code="A-REC")
    pb = create_project(client, tenant_a["headers"], code="B-REC")
    task_b = _task(client, tenant_a["headers"], pb["id"], "TB1", "B任务")

    resp = client.post(
        f"/api/v1/projects/{pa['id']}/construction-records",
        json={"content": "记录", "task_id": task_b["id"]},
        headers=tenant_a["headers"],
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "task_project_mismatch"
    assert _count_rows(
        admin_engine, "construction_records", "tenant_id = :t", {"t": tenant_a["tenant_id"]}
    ) == 0


def test_construction_record_task_in_same_project_ok(client, tenant_a):
    pa = create_project(client, tenant_a["headers"], code="A-ROK")
    task_a = _task(client, tenant_a["headers"], pa["id"], "TA1", "A任务")
    resp = client.post(
        f"/api/v1/projects/{pa['id']}/construction-records",
        json={"content": "记录", "task_id": task_a["id"]},
        headers=tenant_a["headers"],
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["task_id"] == task_a["id"]


def test_construction_record_cross_tenant_task_rejected(client, tenant_a, tenant_b):
    pa = create_project(client, tenant_a["headers"], code="A-XT")
    pb = create_project(client, tenant_b["headers"], code="B-XT")
    task_b = _task(client, tenant_b["headers"], pb["id"], "TB2", "B任务")

    resp = client.post(
        f"/api/v1/projects/{pa['id']}/construction-records",
        json={"content": "记录", "task_id": task_b["id"]},
        headers=tenant_a["headers"],
    )
    # Cross-tenant task is invisible -> not found in this tenant.
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "task_not_found"


def test_import_equipment_cannot_bind_cross_tenant_system(client, tenant_a, tenant_b):
    pa = create_project(client, tenant_a["headers"], code="A-IMP")
    pb = create_project(client, tenant_b["headers"], code="B-IMP")
    _system(client, tenant_b["headers"], pb["id"], "FOREIGN", "外部")

    resp = client.post(
        f"/api/v1/projects/{pa['id']}/equipment/import",
        json=[{"code": "E9", "name": "设备", "system_code": "FOREIGN"}],
        headers=tenant_a["headers"],
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["imported"] == 0
    assert body["rolled_back"] is True
    assert any("not found" in e for e in body["errors"])
