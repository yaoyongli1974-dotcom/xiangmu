"""v0.7.0 master data: equipment models + location tree (real API + PG).

Closes GAP-060-002 (product definition vs on-site instance) and
GAP-060-003 (location hierarchy) at the API boundary, and re-checks that the
new project-scoped permissions behave like every other project permission:

* a plain tenant member (no ``equipment.model.*`` / ``location.*``) is 403;
* a ``project_manager`` project member may manage master data **in its own
  project only**;
* a row of another tenant is not discoverable (404).
"""

from __future__ import annotations

import uuid

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


def _register(client) -> str:
    email = f"md-{uuid.uuid4().hex[:8]}@example.com"
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Passw0rd123",
            "full_name": "Master Data User",
            "tenant_name": "MD Co",
        },
    )
    assert resp.status_code == 201, resp.text
    return email


def _invite_as_member(client, tenant_a, email: str) -> None:
    resp = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": email, "role_codes": ["member"]},
    )
    assert resp.status_code in (200, 201), resp.text


def _attach_project_member(client, tenant_a, project_id: str, email: str, role_codes) -> dict:
    memberships = client.get(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
    )
    assert memberships.status_code == 200, memberships.text
    target = next(m for m in memberships.json() if m["email"] == email)
    added = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=tenant_a["headers"],
        json={"user_id": target["user_id"], "role_codes": list(role_codes)},
    )
    assert added.status_code == 201, added.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    return {"headers": {"Authorization": f"Bearer {login.json()['access_token']}"}}


def _login_as_plain_member(client, tenant_a, email: str) -> dict:
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _model_payload(code: str, **extra) -> dict:
    payload = {
        "code": code,
        "name": f"型号 {code}",
        "manufacturer": "海康威视",
        "model_code": f"DS-{code}",
        "spec": "400万像素",
        "interfaces": "RJ45 / 电源",
        "capabilities": "红外补光",
        "spec_version": "V2.1",
    }
    payload.update(extra)
    return payload


def _location(client, headers, pid: str, code: str, **extra) -> dict:
    payload = {"code": code, "name": f"位置 {code}", "location_type": "building"}
    payload.update(extra)
    resp = client.post(
        f"/api/v1/projects/{pid}/locations", json=payload, headers=headers
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_equipment_model_lifecycle_and_instance_link(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="MD-P1", name="型号项目")
    pid = project["id"]
    other = create_project(client, headers, code="MD-P2", name="另一项目")
    pid_other = other["id"]

    created = client.post(
        f"/api/v1/projects/{pid}/equipment-models",
        json=_model_payload("CAM-001"),
        headers=headers,
    )
    assert created.status_code == 201, created.text
    model = created.json()
    assert model["code"] == "CAM-001"
    assert model["manufacturer"] == "海康威视"
    assert model["status"] == "active"
    assert model["project_id"] == pid

    # project-unique code
    dup = client.post(
        f"/api/v1/projects/{pid}/equipment-models",
        json=_model_payload("CAM-001"),
        headers=headers,
    )
    assert dup.status_code == 409, dup.text
    assert dup.json()["code"] == "equipment_model_code_exists"

    listed = client.get(
        f"/api/v1/projects/{pid}/equipment-models", headers=headers
    )
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] >= 1
    assert any(item["id"] == model["id"] for item in body["items"])

    # row route (no project_id in the path) resolves the owning project
    fetched = client.get(
        f"/api/v1/equipment-models/{model['id']}", headers=headers
    )
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["model_code"] == "DS-CAM-001"

    patched = client.patch(
        f"/api/v1/equipment-models/{model['id']}",
        json={"manufacturer": "大华", "spec_version": "V3.0"},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["manufacturer"] == "大华"
    assert patched.json()["spec_version"] == "V3.0"
    assert patched.json()["code"] == "CAM-001"  # code is immutable

    # the model can be archived and restored through the API (permission text
    # promises "create, update and archive")
    archived = client.patch(
        f"/api/v1/equipment-models/{model['id']}",
        json={"status": "archived"},
        headers=headers,
    )
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "archived"
    restored = client.patch(
        f"/api/v1/equipment-models/{model['id']}",
        json={"status": "active"},
        headers=headers,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["status"] == "active"

    # an on-site instance may reference a model of its own project
    eq = client.post(
        f"/api/v1/projects/{pid}/equipment",
        json={"code": "EQ-MD-1", "name": "枪机", "model_id": model["id"]},
        headers=headers,
    )
    assert eq.status_code == 201, eq.text
    assert eq.json()["model_id"] == model["id"]

    # ... but never one from another project (422 before the DB is hit)
    foreign = client.post(
        f"/api/v1/projects/{pid_other}/equipment-models",
        json=_model_payload("CAM-OTHER"),
        headers=headers,
    )
    assert foreign.status_code == 201, foreign.text
    cross = client.post(
        f"/api/v1/projects/{pid}/equipment",
        json={"code": "EQ-MD-2", "name": "跨项目", "model_id": foreign.json()["id"]},
        headers=headers,
    )
    assert cross.status_code == 422, cross.text
    assert cross.json()["code"] == "model_project_mismatch"

    # ... nor an id that does not exist in this tenant
    ghost = client.post(
        f"/api/v1/projects/{pid}/equipment",
        json={"code": "EQ-MD-3", "name": "不存在", "model_id": str(uuid.uuid4())},
        headers=headers,
    )
    assert ghost.status_code == 422, ghost.text
    assert ghost.json()["code"] == "model_not_found"

    # a model still referenced by equipment cannot be deleted
    in_use = client.delete(
        f"/api/v1/equipment-models/{model['id']}", headers=headers
    )
    assert in_use.status_code == 409, in_use.text
    assert in_use.json()["code"] == "equipment_model_in_use"

    # an unreferenced one can, and disappears from reads
    spare = client.post(
        f"/api/v1/projects/{pid}/equipment-models",
        json=_model_payload("CAM-SPARE"),
        headers=headers,
    )
    assert spare.status_code == 201, spare.text
    removed = client.delete(
        f"/api/v1/equipment-models/{spare.json()['id']}", headers=headers
    )
    assert removed.status_code == 204, removed.text
    gone = client.get(
        f"/api/v1/equipment-models/{spare.json()['id']}", headers=headers
    )
    assert gone.status_code == 404, gone.text
    listed_again = client.get(
        f"/api/v1/projects/{pid}/equipment-models", headers=headers
    )
    assert all(
        item["id"] != spare.json()["id"] for item in listed_again.json()["items"]
    )


def test_location_tree_lifecycle_and_point_link(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="LOC-P1", name="位置项目")
    pid = project["id"]

    building = _location(client, headers, pid, "B1", location_type="building")
    assert building["path"] == "B1"
    assert building["location_type"] == "building"

    floor = _location(
        client, headers, pid, "F1", location_type="floor", parent_id=building["id"]
    )
    assert floor["path"] == "B1/F1"

    room = _location(
        client, headers, pid, "R101", location_type="room", parent_id=floor["id"]
    )
    assert room["path"] == "B1/F1/R101"

    # project-unique code and path
    dup = client.post(
        f"/api/v1/projects/{pid}/locations",
        json={"code": "B1", "name": "重复", "location_type": "building"},
        headers=headers,
    )
    assert dup.status_code == 409, dup.text
    assert dup.json()["code"] == "location_code_exists"

    # the location_type vocabulary is validated by the schema
    bad_type = client.post(
        f"/api/v1/projects/{pid}/locations",
        json={"code": "X1", "name": "非法", "location_type": "spaceship"},
        headers=headers,
    )
    assert bad_type.status_code == 422, bad_type.text

    # a point may reference a location of its own project
    pt = client.post(
        f"/api/v1/projects/{pid}/points",
        json={"code": "PT-LOC-1", "name": "半球", "location_id": room["id"]},
        headers=headers,
    )
    assert pt.status_code == 201, pt.text
    assert pt.json()["location_id"] == room["id"]

    # ... but not one of another project
    other = create_project(client, headers, code="LOC-P2", name="另一项目")
    foreign = _location(
        client, headers, other["id"], "BX", location_type="building"
    )
    cross = client.post(
        f"/api/v1/projects/{pid}/points",
        json={"code": "PT-LOC-2", "name": "跨项目", "location_id": foreign["id"]},
        headers=headers,
    )
    assert cross.status_code == 422, cross.text
    assert cross.json()["code"] == "location_project_mismatch"

    # a node cannot become its own parent, nor move under its own descendant
    self_parent = client.patch(
        f"/api/v1/locations/{building['id']}",
        json={"parent_id": building["id"]},
        headers=headers,
    )
    assert self_parent.status_code == 422, self_parent.text
    assert self_parent.json()["code"] == "location_parent_invalid"

    cycle = client.patch(
        f"/api/v1/locations/{building['id']}",
        json={"parent_id": room["id"]},
        headers=headers,
    )
    assert cycle.status_code == 422, cycle.text
    assert cycle.json()["code"] == "location_parent_invalid"

    # moving a subtree recomputes every descendant path
    second = _location(client, headers, pid, "B2", location_type="building")
    moved = client.patch(
        f"/api/v1/locations/{floor['id']}",
        json={"parent_id": second["id"]},
        headers=headers,
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["path"] == "B2/F1"
    room_after = client.get(
        f"/api/v1/locations/{room['id']}", headers=headers
    )
    assert room_after.status_code == 200, room_after.text
    assert room_after.json()["path"] == "B2/F1/R101"

    # deletion is guarded: children first, then referenced nodes
    has_children = client.delete(
        f"/api/v1/locations/{floor['id']}", headers=headers
    )
    assert has_children.status_code == 409, has_children.text
    assert has_children.json()["code"] == "location_has_children"

    in_use = client.delete(
        f"/api/v1/locations/{room['id']}", headers=headers
    )
    assert in_use.status_code == 409, in_use.text
    assert in_use.json()["code"] == "location_in_use"

    unlinked = client.patch(
        f"/api/v1/points/{pt.json()['id']}", json={"location_id": None},
        headers=headers,
    )
    assert unlinked.status_code == 200, unlinked.text
    assert unlinked.json()["location_id"] is None

    leaf = client.delete(f"/api/v1/locations/{room['id']}", headers=headers)
    assert leaf.status_code == 204, leaf.text
    parent = client.delete(f"/api/v1/locations/{floor['id']}", headers=headers)
    assert parent.status_code == 204, parent.text
    root = client.delete(f"/api/v1/locations/{building['id']}", headers=headers)
    assert root.status_code == 204, root.text

    listed = client.get(f"/api/v1/projects/{pid}/locations", headers=headers)
    assert listed.status_code == 200, listed.text
    remaining = {item["code"] for item in listed.json()["items"]}
    assert "B1" not in remaining and "F1" not in remaining
    assert "B2" in remaining


def test_master_data_permissions_are_project_scoped(client, tenant_a, tenant_b):
    headers = tenant_a["headers"]
    project_a = create_project(client, headers, code="PERM-A", name="项目 A")
    project_b = create_project(client, headers, code="PERM-B", name="项目 B")
    pid_a, pid_b = project_a["id"], project_b["id"]

    # a plain tenant member holds neither master-data permission
    member_email = _register(client)
    _invite_as_member(client, tenant_a, member_email)
    plain = _login_as_plain_member(client, tenant_a, member_email)
    denied_create = client.post(
        f"/api/v1/projects/{pid_a}/equipment-models",
        json=_model_payload("CAM-DENY"),
        headers=plain,
    )
    assert denied_create.status_code == 403, denied_create.text
    assert denied_create.json()["code"] == "permission_denied"
    denied_read = client.get(
        f"/api/v1/projects/{pid_a}/locations", headers=plain
    )
    assert denied_read.status_code == 403, denied_read.text

    # a project_manager project member may manage master data of *its* project
    pm_email = _register(client)
    _invite_as_member(client, tenant_a, pm_email)
    pm = _attach_project_member(
        client, tenant_a, pid_a, pm_email, ["project_manager"]
    )
    ok = client.post(
        f"/api/v1/projects/{pid_a}/equipment-models",
        json=_model_payload("CAM-PM"),
        headers=pm["headers"],
    )
    assert ok.status_code == 201, ok.text
    ok_loc = client.post(
        f"/api/v1/projects/{pid_a}/locations",
        json={"code": "PM-B1", "name": "PM 楼栋", "location_type": "building"},
        headers=pm["headers"],
    )
    assert ok_loc.status_code == 201, ok_loc.text

    # ... and nothing of another project
    denied_other = client.post(
        f"/api/v1/projects/{pid_b}/equipment-models",
        json=_model_payload("CAM-PM-B"),
        headers=pm["headers"],
    )
    assert denied_other.status_code == 403, denied_other.text
    assert denied_other.json()["code"] == "permission_denied"

    # a row of another tenant is not discoverable at all
    beta_project = create_project(
        client, tenant_b["headers"], code="BETA-P", name="Beta 项目"
    )
    beta_model = client.post(
        f"/api/v1/projects/{beta_project['id']}/equipment-models",
        json=_model_payload("CAM-BETA"),
        headers=tenant_b["headers"],
    )
    assert beta_model.status_code == 201, beta_model.text
    cross_tenant = client.get(
        f"/api/v1/equipment-models/{beta_model.json()['id']}", headers=headers
    )
    assert cross_tenant.status_code == 404, cross_tenant.text
    assert cross_tenant.json()["code"] == "not_found"
