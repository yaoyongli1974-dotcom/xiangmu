"""Integration: organization tree and project lifecycle with RBAC."""

from __future__ import annotations

import pytest
from helpers import create_org, create_project

pytestmark = pytest.mark.integration


def test_organization_tree_crud(client, tenant_a):
    root = create_org(client, tenant_a["headers"], code="HQ", name="Headquarters")
    child = create_org(
        client, tenant_a["headers"], code="ENG", name="Engineering", parent_id=root["id"]
    )
    grandchild = create_org(
        client, tenant_a["headers"], code="ELEC", name="Electrical", parent_id=child["id"]
    )
    assert grandchild["path"] == "HQ/ENG/ELEC"

    duplicate = client.post(
        "/api/v1/organizations",
        json={"code": "HQ", "name": "Duplicate"},
        headers=tenant_a["headers"],
    )
    assert duplicate.status_code == 409

    tree = client.get("/api/v1/organizations/tree", headers=tenant_a["headers"])
    assert tree.status_code == 200
    assert tree.json()[0]["code"] == "HQ"
    assert tree.json()[0]["children"][0]["children"][0]["code"] == "ELEC"

    cannot_delete_parent = client.delete(
        f"/api/v1/organizations/{root['id']}", headers=tenant_a["headers"]
    )
    assert cannot_delete_parent.status_code == 409

    assert (
        client.delete(
            f"/api/v1/organizations/{grandchild['id']}", headers=tenant_a["headers"]
        ).status_code
        == 204
    )
    updated = client.patch(
        f"/api/v1/organizations/{child['id']}",
        json={"name": "Engineering Dept"},
        headers=tenant_a["headers"],
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Engineering Dept"


def test_project_lifecycle(client, tenant_a):
    project = create_project(client, tenant_a["headers"], code="P-001", name="Metro")
    project_id = project["id"]

    # New projects enter the 7-state lifecycle as ``draft``.
    assert project["status"] == "draft"

    listed = client.get("/api/v1/projects", headers=tenant_a["headers"])
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    updated = client.patch(
        f"/api/v1/projects/{project_id}",
        json={"name": "Metro Line 1"},
        headers=tenant_a["headers"],
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Metro Line 1"
    assert updated.json()["status"] == "draft"

    # Status is domain-service enforced via the transition endpoint; directly
    # patching the status field is not allowed.
    direct = client.patch(
        f"/api/v1/projects/{project_id}",
        json={"status": "active"},
        headers=tenant_a["headers"],
    )
    assert direct.status_code == 200
    assert direct.json()["status"] == "draft"

    # draft -> planned -> active.
    planned = client.post(
        f"/api/v1/projects/{project_id}/transition",
        json={"to_status": "planned"},
        headers=tenant_a["headers"],
    )
    assert planned.status_code == 200, planned.text
    assert planned.json()["status"] == "planned"

    active = client.post(
        f"/api/v1/projects/{project_id}/transition",
        json={"to_status": "active"},
        headers=tenant_a["headers"],
    )
    assert active.status_code == 200, active.text
    assert active.json()["status"] == "active"

    # Illegal transition (draft -> archived) is rejected.
    illegal = client.post(
        f"/api/v1/projects/{project_id}/transition",
        json={"to_status": "archived"},
        headers=tenant_a["headers"],
    )
    assert illegal.status_code == 422
    assert "Illegal project transition" in illegal.json()["message"]

    history = client.get(
        f"/api/v1/projects/{project_id}/history", headers=tenant_a["headers"]
    )
    assert history.status_code == 200
    transitions = [(h["from_status"], h["to_status"]) for h in history.json()]
    assert (None, "draft") in transitions
    assert ("draft", "planned") in transitions
    assert ("planned", "active") in transitions

    # active -> completed requires all key tasks done / issues closed; with none
    # open it succeeds.
    completed = client.post(
        f"/api/v1/projects/{project_id}/transition",
        json={"to_status": "completed"},
        headers=tenant_a["headers"],
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"

    archived = client.post(
        f"/api/v1/projects/{project_id}/transition",
        json={"to_status": "archived"},
        headers=tenant_a["headers"],
    )
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "archived"

    # An archived project cannot transition back to active directly.
    reopen = client.post(
        f"/api/v1/projects/{project_id}/transition",
        json={"to_status": "active"},
        headers=tenant_a["headers"],
    )
    assert reopen.status_code == 422

    filtered = client.get(
        "/api/v1/projects", headers=tenant_a["headers"], params={"status": "archived"}
    )
    assert filtered.json()["total"] == 1

    duplicate = client.post(
        "/api/v1/projects",
        json={"code": "P-001", "name": "Duplicate"},
        headers=tenant_a["headers"],
    )
    assert duplicate.status_code == 409


def test_project_members_add_and_remove(client, tenant_a, tenant_b):
    invite = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": tenant_b["email"], "role_codes": ["member"]},
    )
    assert invite.status_code == 201, invite.text

    project = create_project(client, tenant_a["headers"], code="P-010")
    added = client.post(
        f"/api/v1/projects/{project['id']}/members",
        headers=tenant_a["headers"],
        json={"user_id": tenant_b["user_id"], "role_codes": ["viewer"]},
    )
    assert added.status_code == 201, added.text
    assert added.json()["roles"] == ["viewer"]

    members = client.get(
        f"/api/v1/projects/{project['id']}/members", headers=tenant_a["headers"]
    )
    assert members.status_code == 200
    assert [item["user_id"] for item in members.json()] == [tenant_b["user_id"]]

    removed = client.delete(
        f"/api/v1/projects/{project['id']}/members/{tenant_b['user_id']}",
        headers=tenant_a["headers"],
    )
    assert removed.status_code == 204
    members = client.get(
        f"/api/v1/projects/{project['id']}/members", headers=tenant_a["headers"]
    )
    assert members.json() == []


def test_member_role_cannot_create_project(client, tenant_a, tenant_b):
    invite = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": tenant_b["email"], "role_codes": ["member"]},
    )
    assert invite.status_code == 201

    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": tenant_b["email"],
            "password": "Passw0rd123",
            "tenant_code": "alpha",
        },
    )
    member_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    denied = client.post(
        "/api/v1/projects",
        json={"code": "NOPE", "name": "Nope"},
        headers=member_headers,
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "permission_denied"

    readable = client.get("/api/v1/projects", headers=member_headers)
    assert readable.status_code == 200

    audit = client.get(
        "/api/v1/audit",
        headers=tenant_a["headers"],
        params={"action": "security.denied"},
    )
    assert audit.status_code == 200
    assert audit.json()["total"] == 1

    by_permission = client.get(
        "/api/v1/audit",
        headers=tenant_a["headers"],
        params={"permission": "project.create"},
    )
    assert by_permission.status_code == 200
    assert by_permission.json()["total"] == 1


def test_role_crud_and_permission_catalog(client, tenant_a):
    catalog = client.get("/api/v1/permissions", headers=tenant_a["headers"])
    assert catalog.status_code == 200
    # v0.1.0 catalog (22) + v0.2.0 additions (12) + v0.3.0 additions (10)
    # + v0.4.0 additions (9) + v0.5.0 additions (6) + v0.6.0 additions (5).
    assert len(catalog.json()) == 114

    created = client.post(
        "/api/v1/roles",
        headers=tenant_a["headers"],
        json={
            "code": "auditor",
            "name": "Auditor",
            "scope": "tenant",
            "permission_codes": ["audit.read", "project.read"],
        },
    )
    assert created.status_code == 201, created.text
    role = created.json()
    assert role["permissions"] == ["audit.read", "project.read"]

    listed = client.get("/api/v1/roles", headers=tenant_a["headers"])
    assert listed.status_code == 200
    assert "auditor" in {item["code"] for item in listed.json()}

    updated = client.patch(
        f"/api/v1/roles/{role['id']}",
        headers=tenant_a["headers"],
        json={"name": "Senior Auditor", "permission_codes": ["audit.read"]},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Senior Auditor"
    assert updated.json()["permissions"] == ["audit.read"]

    builtin = next(
        item for item in listed.json() if item["code"] == "tenant_owner"
    )
    protected = client.patch(
        f"/api/v1/roles/{builtin['id']}",
        headers=tenant_a["headers"],
        json={"name": "Hijacked"},
    )
    assert protected.status_code == 403
    assert protected.json()["code"] == "builtin_role_protected"

    deleted = client.delete(
        f"/api/v1/roles/{role['id']}", headers=tenant_a["headers"]
    )
    assert deleted.status_code == 204


def test_create_second_tenant_and_path_tenant_switch(client, tenant_a):
    created = client.post(
        "/api/v1/tenants",
        headers=tenant_a["headers"],
        json={"code": "gamma", "name": "Gamma"},
    )
    assert created.status_code == 201, created.text
    gamma = created.json()

    listed = client.get("/api/v1/tenants", headers=tenant_a["headers"])
    assert listed.status_code == 200
    ids = {item["id"] for item in listed.json()}
    assert {tenant_a["tenant_id"], gamma["id"]} <= ids

    # Path tenant differs from the token tenant; membership check + rebind.
    detail = client.get(f"/api/v1/tenants/{gamma['id']}", headers=tenant_a["headers"])
    assert detail.status_code == 200
    assert detail.json()["code"] == "gamma"

    roles = client.get("/api/v1/roles", headers=tenant_a["headers"])
    assert roles.status_code == 200
    assert len(roles.json()) == 6
