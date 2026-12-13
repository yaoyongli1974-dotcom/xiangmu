"""Integration: engineering systems, equipment, points, bindings, records (v0.3.0)."""

from __future__ import annotations

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


def _system(client, headers, project_id, code, name, parent_id=None, **kw):
    payload = {"code": code, "name": name, **kw}
    if parent_id:
        payload["parent_id"] = parent_id
    resp = client.post(f"/api/v1/projects/{project_id}/systems", json=payload, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _equipment(client, headers, project_id, code, name, **kw):
    resp = client.post(
        f"/api/v1/projects/{project_id}/equipment",
        json={"code": code, "name": name, **kw},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _point(client, headers, project_id, code, name, **kw):
    resp = client.post(
        f"/api/v1/projects/{project_id}/points",
        json={"code": code, "name": name, **kw},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# --------------------------------------------------------------------------- systems


def test_engineering_system_tree(client, tenant_a):
    project = create_project(client, tenant_a["headers"], code="ENG-P")
    pid = project["id"]

    root = _system(client, tenant_a["headers"], pid, "ELV", "弱电系统", category="system")
    child = _system(
        client, tenant_a["headers"], pid, "CCTV", "视频监控", parent_id=root["id"]
    )
    assert child["path"] == "ELV/CCTV"
    assert child["parent_id"] == root["id"]

    tree = client.get(f"/api/v1/projects/{pid}/systems", headers=tenant_a["headers"])
    assert tree.status_code == 200, tree.text
    nodes = tree.json()
    assert len(nodes) == 1
    assert nodes[0]["code"] == "ELV"
    assert len(nodes[0]["children"]) == 1
    assert nodes[0]["children"][0]["code"] == "CCTV"


def test_engineering_system_update_and_delete(client, tenant_a):
    project = create_project(client, tenant_a["headers"], code="ENG-P2")
    pid = project["id"]
    root = _system(client, tenant_a["headers"], pid, "BAS", "楼控系统")

    updated = client.patch(
        f"/api/v1/systems/{root['id']}",
        json={"name": "楼宇自控系统", "sort_no": 5},
        headers=tenant_a["headers"],
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "楼宇自控系统"
    assert updated.json()["sort_no"] == 5

    # Cannot delete a parent that has children.
    _system(client, tenant_a["headers"], pid, "BAS-SUB", "子节点", parent_id=root["id"])
    blocked = client.delete(f"/api/v1/systems/{root['id']}", headers=tenant_a["headers"])
    assert blocked.status_code == 409, blocked.text

    # Delete the leaf, then the parent.
    tree = client.get(f"/api/v1/projects/{pid}/systems", headers=tenant_a["headers"]).json()
    leaf_id = tree[0]["children"][0]["id"]
    assert (
        client.delete(f"/api/v1/systems/{leaf_id}", headers=tenant_a["headers"]).status_code
        == 204
    )
    assert (
        client.delete(f"/api/v1/systems/{root['id']}", headers=tenant_a["headers"]).status_code
        == 204
    )


def test_engineering_system_conflicts_and_validation(client, tenant_a):
    project = create_project(client, tenant_a["headers"], code="ENG-P3")
    pid = project["id"]
    _system(client, tenant_a["headers"], pid, "FAS", "消防系统")

    dup = client.post(
        f"/api/v1/projects/{pid}/systems",
        json={"code": "FAS", "name": "重复"},
        headers=tenant_a["headers"],
    )
    assert dup.status_code == 409, dup.text

    # Parent that does not exist -> validation error.
    bad_parent = client.post(
        f"/api/v1/projects/{pid}/systems",
        json={"code": "X", "name": "X", "parent_id": "00000000-0000-0000-0000-000000000000"},
        headers=tenant_a["headers"],
    )
    assert bad_parent.status_code in (404, 422)


# -------------------------------------------------------------------------- equipment


def test_equipment_crud_and_list(client, tenant_a):
    project = create_project(client, tenant_a["headers"], code="EQ-P")
    pid = project["id"]
    system = _system(client, tenant_a["headers"], pid, "CCTV2", "视频监控")

    created = _equipment(
        client,
        tenant_a["headers"],
        pid,
        "CAM-001",
        "半球摄像机",
        system_id=system["id"],
        category="equipment",
        spec="2MP",
        quantity=4,
    )
    assert created["code"] == "CAM-001"
    assert created["system_id"] == system["id"]

    listed = client.get(f"/api/v1/projects/{pid}/equipment", headers=tenant_a["headers"])
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] == 1
    assert body["items"][0]["code"] == "CAM-001"

    # Filter by system.
    filtered = client.get(
        f"/api/v1/projects/{pid}/equipment",
        params={"system_id": system["id"]},
        headers=tenant_a["headers"],
    )
    assert filtered.json()["total"] == 1
    none = client.get(
        f"/api/v1/projects/{pid}/equipment",
        params={"system_id": "00000000-0000-0000-0000-000000000000"},
        headers=tenant_a["headers"],
    )
    assert none.json()["total"] == 0

    updated = client.patch(
        f"/api/v1/equipment/{created['id']}",
        json={"quantity": 6},
        headers=tenant_a["headers"],
    )
    assert updated.status_code == 200, updated.text
    assert str(updated.json()["quantity"]) in ("6", "6.000")
    # Status now changes only through the state-machine endpoint.
    moved = client.post(
        f"/api/v1/equipment/{created['id']}/transitions",
        json={"to_status": "delivered"},
        headers=tenant_a["headers"],
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["status"] == "delivered"
    assert moved.json()["from_status"] == "planned"

    dup = client.post(
        f"/api/v1/projects/{pid}/equipment",
        json={"code": "CAM-001", "name": "重复"},
        headers=tenant_a["headers"],
    )
    assert dup.status_code == 409, dup.text


def test_equipment_import_all_or_nothing(client, tenant_a):
    project = create_project(client, tenant_a["headers"], code="EQ-IMP")
    pid = project["id"]
    system = _system(client, tenant_a["headers"], pid, "SYS1", "系统一")

    ok = client.post(
        f"/api/v1/projects/{pid}/equipment/import",
        json=[
            {"code": "E1", "name": "设备一", "system_code": "SYS1", "quantity": 2},
            {"code": "E2", "name": "设备二"},
        ],
        headers=tenant_a["headers"],
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["imported"] == 2
    assert ok.json()["errors"] == []

    # A batch with one bad system_code imports nothing.
    bad = client.post(
        f"/api/v1/projects/{pid}/equipment/import",
        json=[
            {"code": "E3", "name": "设备三"},
            {"code": "E4", "name": "设备四", "system_code": "NOPE"},
        ],
        headers=tenant_a["headers"],
    )
    assert bad.status_code == 200, bad.text
    assert bad.json()["imported"] == 0
    assert len(bad.json()["errors"]) == 1

    listed = client.get(f"/api/v1/projects/{pid}/equipment", headers=tenant_a["headers"])
    assert listed.json()["total"] == 2  # only E1/E2 persisted
    assert system["id"]  # silence unused warnings


# ----------------------------------------------------------------------------- points


def test_points_crud_and_import(client, tenant_a):
    project = create_project(client, tenant_a["headers"], code="PT-P")
    pid = project["id"]

    pt = _point(
        client, tenant_a["headers"], pid, "P-01", "一层大厅", floor="1F", area="A", room="大厅"
    )
    assert pt["code"] == "P-01"
    assert pt["status"] == "open"

    updated = client.patch(
        f"/api/v1/points/{pt['id']}",
        json={"location": "东侧墙面"},
        headers=tenant_a["headers"],
    )
    assert updated.status_code == 200, updated.text
    moved = client.post(
        f"/api/v1/points/{pt['id']}/transitions",
        json={"to_status": "installed"},
        headers=tenant_a["headers"],
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["status"] == "installed"

    imported = client.post(
        f"/api/v1/projects/{pid}/points/import",
        json=[
            {"code": "P-02", "name": "二层机房", "floor": "2F"},
            {"code": "P-03", "name": "三层走廊", "floor": "3F"},
        ],
        headers=tenant_a["headers"],
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["imported"] == 2

    listed = client.get(f"/api/v1/projects/{pid}/points", headers=tenant_a["headers"])
    assert listed.json()["total"] == 3


# --------------------------------------------------------------------------- bindings


def test_equipment_point_binding(client, tenant_a):
    project = create_project(client, tenant_a["headers"], code="BND-P")
    pid = project["id"]
    eq = _equipment(client, tenant_a["headers"], pid, "CAM-1", "摄像机")
    pt = _point(client, tenant_a["headers"], pid, "PT-1", "大厅点位")

    bind = client.post(
        f"/api/v1/equipment/{eq['id']}/bindings",
        json={"equipment_id": eq["id"], "point_id": pt["id"], "quantity": 2},
        headers=tenant_a["headers"],
    )
    assert bind.status_code == 201, bind.text
    assert bind.json()["point_id"] == pt["id"]

    # Duplicate binding rejected.
    dup = client.post(
        f"/api/v1/equipment/{eq['id']}/bindings",
        json={"equipment_id": eq["id"], "point_id": pt["id"]},
        headers=tenant_a["headers"],
    )
    assert dup.status_code == 409, dup.text

    listed = client.get(f"/api/v1/equipment/{eq['id']}/bindings", headers=tenant_a["headers"])
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    removed = client.delete(f"/api/v1/bindings/{bind.json()['id']}", headers=tenant_a["headers"])
    assert removed.status_code == 204


# ----------------------------------------------------------------------- construction records


def test_construction_records_lifecycle(client, tenant_a):
    project = create_project(client, tenant_a["headers"], code="CR-P")
    pid = project["id"]
    pt = _point(client, tenant_a["headers"], pid, "PT-CR", "记录点位")

    rec = client.post(
        f"/api/v1/projects/{pid}/construction-records",
        json={
            "content": "完成点位定位",
            "record_type": "positioning",
            "point_id": pt["id"],
            "progress": 30,
        },
        headers=tenant_a["headers"],
    )
    assert rec.status_code == 201, rec.text
    assert rec.json()["record_type"] == "positioning"
    assert rec.json()["progress"] == 30

    updated = client.patch(
        f"/api/v1/construction-records/{rec.json()['id']}",
        json={"progress": 60},
        headers=tenant_a["headers"],
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["progress"] == 60
    moved = client.post(
        f"/api/v1/construction-records/{rec.json()['id']}/transitions",
        json={"to_status": "completed"},
        headers=tenant_a["headers"],
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["status"] == "completed"
    listed_after = client.get(
        f"/api/v1/projects/{pid}/construction-records",
        params={"point_id": pt["id"]},
        headers=tenant_a["headers"],
    ).json()
    assert listed_after["items"][0]["progress"] == 100

    listed = client.get(
        f"/api/v1/projects/{pid}/construction-records",
        params={"point_id": pt["id"]},
        headers=tenant_a["headers"],
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1

    # Progress out of range is rejected.
    bad = client.post(
        f"/api/v1/projects/{pid}/construction-records",
        json={"content": "x", "progress": 150},
        headers=tenant_a["headers"],
    )
    assert bad.status_code == 422
