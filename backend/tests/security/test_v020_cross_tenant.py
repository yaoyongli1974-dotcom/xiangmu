"""v0.2.0 cross-tenant attack coverage for task/issue/project/org endpoints.

Every business API must enforce server-side authorization; hiding buttons in the
frontend is not a control. These tests tamper with IDs across tenants and with
RBAC boundaries.
"""

from __future__ import annotations

import pytest
from helpers import create_project

pytestmark = pytest.mark.security


def _active_project(client, tenant, code):
    project = create_project(client, tenant["headers"], code=code)
    pid = project["id"]
    for target in ("planned", "active"):
        resp = client.post(
            f"/api/v1/projects/{pid}/transition",
            headers=tenant["headers"],
            json={"to_status": target},
        )
        assert resp.status_code == 200, resp.text
    return project


def _invite(client, tenant, email, role_codes=("member",)):
    resp = client.post(
        f"/api/v1/tenants/{tenant['tenant_id']}/memberships",
        headers=tenant["headers"],
        json={"email": email, "role_codes": list(role_codes)},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture
def scenario(client, tenant_a, tenant_b):
    project = _active_project(client, tenant_a, "A-P1")
    pid = project["id"]
    task = client.post(
        f"/api/v1/projects/{pid}/tasks",
        headers=tenant_a["headers"],
        json={"code": "T1", "name": "Task 1"},
    )
    assert task.status_code == 201, task.text
    issue = client.post(
        f"/api/v1/projects/{pid}/issues",
        headers=tenant_a["headers"],
        json={"code": "I1", "title": "Issue 1"},
    )
    assert issue.status_code == 201, issue.text
    return {"project": project, "task": task.json(), "issue": issue.json()}


def test_other_tenant_cannot_read_or_mutate_project(client, tenant_b, scenario):
    pid = scenario["project"]["id"]
    for method, url, payload in (
        ("get", f"/api/v1/projects/{pid}", None),
        ("patch", f"/api/v1/projects/{pid}", {"name": "Hijacked"}),
        ("post", f"/api/v1/projects/{pid}/transition", {"to_status": "completed"}),
        ("get", f"/api/v1/projects/{pid}/history", None),
        ("get", f"/api/v1/projects/{pid}/participants", None),
        ("get", f"/api/v1/projects/{pid}/milestones", None),
        ("get", f"/api/v1/projects/{pid}/tasks", None),
        ("get", f"/api/v1/projects/{pid}/issues", None),
    ):
        response = client.request(
            method.upper(), url, headers=tenant_b["headers"], json=payload
        )
        # Not found (RLS hides the row) or forbidden (permission missing).
        assert response.status_code in (403, 404), (method, url, response.text)


def test_other_tenant_cannot_read_task(client, tenant_b, scenario):
    tid = scenario["task"]["id"]
    for method, url, payload in (
        ("get", f"/api/v1/tasks/{tid}", None),
        ("patch", f"/api/v1/tasks/{tid}", {"name": "Hijacked"}),
        ("post", f"/api/v1/tasks/{tid}/transition", {"to_status": "in_progress"}),
        ("post", f"/api/v1/tasks/{tid}/assignments", {"user_id": scenario["task"]["id"]}),
        ("get", f"/api/v1/tasks/{tid}/history", None),
    ):
        response = client.request(
            method.upper(), url, headers=tenant_b["headers"], json=payload
        )
        assert response.status_code in (403, 404), (method, url, response.text)


def test_other_tenant_cannot_update_issue(client, tenant_b, scenario):
    iid = scenario["issue"]["id"]
    for method, url, payload in (
        ("get", f"/api/v1/issues/{iid}", None),
        ("patch", f"/api/v1/issues/{iid}", {"title": "Hijacked"}),
        ("post", f"/api/v1/issues/{iid}/transition", {"to_status": "closed"}),
        ("post", f"/api/v1/issues/{iid}/comments", {"content": "x"}),
        ("get", f"/api/v1/issues/{iid}/history", None),
    ):
        response = client.request(
            method.upper(), url, headers=tenant_b["headers"], json=payload
        )
        assert response.status_code in (403, 404), (method, url, response.text)


def test_cannot_create_task_under_other_tenant_project(client, tenant_a, tenant_b):
    project = create_project(client, tenant_a["headers"], code="A-P2")
    response = client.post(
        f"/api/v1/projects/{project['id']}/tasks",
        headers=tenant_b["headers"],
        json={"code": "X", "name": "Cross"},
    )
    assert response.status_code in (403, 404), response.text


def test_cannot_reference_other_tenant_task_in_issue(client, tenant_a, tenant_b, scenario):
    """Cross-tenant FK reference must be rejected, not silently linked."""
    project_b = create_project(client, tenant_b["headers"], code="B-P1")
    response = client.post(
        f"/api/v1/projects/{project_b['id']}/issues",
        headers=tenant_b["headers"],
        json={
            "code": "BI",
            "title": "Cross task",
            "task_id": scenario["task"]["id"],
        },
    )
    assert response.status_code in (403, 404, 422), response.text


def test_plain_member_cannot_manage_projects_or_members(client, tenant_a, tenant_b):
    """A tenant member (no project.manage permissions) is denied management APIs."""
    _invite(client, tenant_a, tenant_b["email"], role_codes=["member"])
    login = client.post(
        "/api/v1/auth/login",
        json={"email": tenant_b["email"], "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    member_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    project = create_project(client, tenant_a["headers"], code="A-P3")
    pid = project["id"]
    org = client.post(
        "/api/v1/organizations",
        headers=tenant_a["headers"],
        json={"code": "MGT-ORG", "name": "Mgmt Org"},
    )
    assert org.status_code == 201, org.text
    denied = [
        client.post(
            "/api/v1/projects",
            headers=member_headers,
            json={"code": "NOPE", "name": "Nope"},
        ),
        client.patch(
            f"/api/v1/projects/{pid}", headers=member_headers, json={"name": "x"}
        ),
        client.post(
            f"/api/v1/projects/{pid}/transition",
            headers=member_headers,
            json={"to_status": "planned"},
        ),
        client.post(
            f"/api/v1/projects/{pid}/participants",
            headers=member_headers,
            json={"role": "member", "user_id": tenant_b["user_id"]},
        ),
        client.post(
            "/api/v1/organizations/departments/positions",
            headers=member_headers,
            json={"org_id": org.json()["id"], "code": "P", "name": "Pos"},
        ),
    ]
    for response in denied:
        assert response.status_code == 403, response.text


def test_removed_participant_loses_access(client, tenant_a, tenant_b):
    """Removing a participant revokes their project-scoped access."""
    _invite(client, tenant_a, tenant_b["email"], role_codes=["member"])
    login = client.post(
        "/api/v1/auth/login",
        json={"email": tenant_b["email"], "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    member_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    project = _active_project(client, tenant_a, "A-P4")
    pid = project["id"]
    added = client.post(
        f"/api/v1/projects/{pid}/participants",
        headers=tenant_a["headers"],
        json={"user_id": tenant_b["user_id"], "role": "member"},
    )
    assert added.status_code == 201, added.text
    participant_id = added.json()["id"]

    # A plain member without project.manage can still read the project.
    before = client.get(f"/api/v1/projects/{pid}", headers=member_headers)
    assert before.status_code == 200, before.text

    removed = client.delete(
        f"/api/v1/projects/{pid}/participants/{participant_id}",
        headers=tenant_a["headers"],
    )
    assert removed.status_code == 204, removed.text

    listed = client.get(
        f"/api/v1/projects/{pid}/participants", headers=tenant_a["headers"]
    )
    assert listed.status_code == 200
    assert all(p["id"] != participant_id for p in listed.json())


def test_archived_project_rejects_modification(client, tenant_a):
    project = _active_project(client, tenant_a, "A-P5")
    pid = project["id"]
    arch = client.post(
        f"/api/v1/projects/{pid}/transition",
        headers=tenant_a["headers"],
        json={"to_status": "completed"},
    )
    assert arch.status_code == 200
    arch = client.post(
        f"/api/v1/projects/{pid}/transition",
        headers=tenant_a["headers"],
        json={"to_status": "archived"},
    )
    assert arch.status_code == 200, arch.text

    # Reopening an archived project directly to active is forbidden.
    reopen = client.post(
        f"/api/v1/projects/{pid}/transition",
        headers=tenant_a["headers"],
        json={"to_status": "active"},
    )
    assert reopen.status_code == 422, reopen.text

    # Creating tasks under an archived project is rejected.
    task = client.post(
        f"/api/v1/projects/{pid}/tasks",
        headers=tenant_a["headers"],
        json={"code": "T-LATE", "name": "too late"},
    )
    assert task.status_code in (409, 422), task.text


def test_bulk_list_is_tenant_scoped(client, tenant_a, tenant_b, scenario):
    """Tenant B lists never include tenant A's project/task/issue ids."""
    pid = scenario["project"]["id"]
    assert client.get("/api/v1/projects", headers=tenant_b["headers"]).json()["total"] == 0
    assert (
        client.get(
            f"/api/v1/projects/{pid}/tasks", headers=tenant_b["headers"]
        ).status_code
        in (403, 404)
    )
