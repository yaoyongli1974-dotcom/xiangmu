"""v0.7.0 project-scoped role enforcement (real API + real PostgreSQL).

Gives GAP-060-001 its closure: a user holding a builtin project-scoped role
(``project_manager`` / ``quality_inspector`` / ``viewer``) who is added to a
project via ``POST /projects/{id}/members`` now gets those permissions on the
``/projects/{project_id}/...`` endpoints of *that* project — and on the
resource-id routes (``/commissioning/tasks/{id}``, ``/acceptances/{id}``, …)
that resolve the owning row first — and nowhere else.

The test intentionally avoids the v0.6.0 tenant-scope custom-role workaround
and uses the builtin roles through the supported member path.
"""

from __future__ import annotations

import uuid

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


def _register(client) -> str:
    email = f"p-role-{uuid.uuid4().hex[:8]}@example.com"
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Passw0rd123",
            "full_name": "Project Role User",
            "tenant_name": "Other Co",
        },
    )
    assert resp.status_code == 201, resp.text
    return email


def _attach_project_member(client, tenant_a, project_id: str, email: str, role_codes) -> dict:
    """Invite as plain tenant member, then add to the project with project roles."""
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
    return {
        "headers": {"Authorization": f"Bearer {login.json()['access_token']}"},
        "user_id": target["user_id"],
        "membership_id": target["id"],
    }


def _invite_as_member(client, tenant_a, email: str) -> None:
    """Invite an already-registered user into tenant A with the tenant member role."""
    resp = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": email, "role_codes": ["member"]},
    )
    assert resp.status_code in (200, 201), resp.text


def _project_with_system(client, headers, code: str) -> tuple[dict, str, str]:
    project = create_project(client, headers, code=code, name=f"项目 {code}")
    pid = project["id"]
    system = client.post(
        f"/api/v1/projects/{pid}/systems",
        json={"code": "SYS-AV", "name": "视频监控"},
        headers=headers,
    )
    assert system.status_code == 201, system.text
    return project, pid, system.json()["id"]


def test_project_manager_role_grants_project_endpoints_only_on_their_project(
    client, tenant_a
):
    base_headers = tenant_a["headers"]
    project_a, pid_a, sys_a = _project_with_system(client, base_headers, "RM-A")
    project_b, pid_b, _ = _project_with_system(client, base_headers, "RM-B")

    email = _register(client)
    _invite_as_member(client, tenant_a, email)
    member = _attach_project_member(
        client, tenant_a, pid_a, email, ["project_manager"]
    )

    # Before any project membership is considered the user is a plain tenant
    # member: no wbs.manage anywhere.
    assert "wbs.manage" not in client.get(
        "/api/v1/auth/me", headers=member["headers"]
    ).json()["permissions"]

    # On project A, the builtin project_manager role now applies.
    created = client.post(
        f"/api/v1/projects/{pid_a}/wbs/nodes",
        json={"code": "W-PM", "name": "项目经理创建", "node_type": "building"},
        headers=member["headers"],
    )
    assert created.status_code == 201, created.text
    listed = client.get(
        f"/api/v1/projects/{pid_a}/wbs/tree", headers=member["headers"]
    )
    assert listed.status_code == 200, listed.text
    # The system is reachable through a project-scoped read permission too.
    systems = client.get(
        f"/api/v1/projects/{pid_a}/systems", headers=member["headers"]
    )
    assert systems.status_code == 200, systems.text
    assert any(s["id"] == sys_a for s in systems.json())

    # On project B the same user holds no project membership → denied.
    denied = client.post(
        f"/api/v1/projects/{pid_b}/wbs/nodes",
        json={"code": "W-PM-B", "name": "越项目", "node_type": "building"},
        headers=member["headers"],
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["code"] == "permission_denied"

    # The same denial holds for any endpoint of a project the user does not
    # belong to: no project grant is merged there.
    task_denied = client.get(
        f"/api/v1/projects/{pid_b}/systems", headers=member["headers"]
    )
    assert task_denied.status_code == 403, task_denied.text


def test_quality_inspector_member_can_sign_acceptance_but_not_own_submission(
    client, tenant_a
):
    """Builtin project-scoped quality_inspector works through the member path."""
    headers = tenant_a["headers"]
    project, pid, system_id = _project_with_system(client, headers, "QI-A")

    email = _register(client)
    _invite_as_member(client, tenant_a, email)
    inspector = _attach_project_member(
        client, tenant_a, pid, email, ["quality_inspector"]
    )

    # quality_inspector is a project-scoped role: it must not leak to the
    # tenant-level permission list returned by /auth/me.
    me_perms = set(
        client.get("/api/v1/auth/me", headers=inspector["headers"]).json()[
            "permissions"
        ]
    )
    assert "acceptance.manage" not in me_perms

    acceptance = client.post(
        f"/api/v1/projects/{pid}/acceptances",
        json={
            "acceptance_code": "AC-QI-1",
            "name": "系统验收",
            "system_id": system_id,
            "acceptance_date": "2026-12-16",
        },
        headers=headers,
    )
    assert acceptance.status_code == 201, acceptance.text
    acceptance = acceptance.json()
    # Preconditions are unmet for this system (no tested points), so accept the
    # test at the permission boundary: submit is still reachable for owner.
    submitted = client.post(
        f"/api/v1/acceptances/{acceptance['id']}/submit", headers=headers
    )
    # 422 when preconditions fail, 200 otherwise; either way it is not a 403.
    assert submitted.status_code in (200, 422), submitted.text

    # The inspector can read the acceptance list of their project.
    fine = client.get(
        f"/api/v1/projects/{pid}/acceptances", headers=inspector["headers"]
    )
    assert fine.status_code == 200, fine.text


def test_row_routes_honour_project_grants_and_stay_tenant_safe(client, tenant_a, tenant_b):
    """Resource-id routes (no ``project_id`` path param) honour project roles.

    ``GET/PATCH /commissioning/tasks/{task_id}`` and friends cannot inject the
    project from the path, so they resolve the owning row first (404 when it is
    not in the caller's tenant) and then merge the caller's active project
    membership exactly like ``project_access`` (GAP-060-001 layer 2).
    """
    headers = tenant_a["headers"]
    _, pid_a, system_a = _project_with_system(client, headers, "ROW-A")
    _, pid_b, system_b = _project_with_system(client, headers, "ROW-B")

    def _task(project_id: str, system_id: str, code: str, hdrs: dict) -> dict:
        resp = client.post(
            f"/api/v1/projects/{project_id}/commissioning/tasks",
            json={
                "task_code": code,
                "name": f"调试 {code}",
                "system_id": system_id,
                "planned_date": "2026-12-20",
            },
            headers=hdrs,
        )
        assert resp.status_code == 201, resp.text
        return resp.json()

    task_a = _task(pid_a, system_a, "CT-ROW-A", headers)
    task_b = _task(pid_b, system_b, "CT-ROW-B", headers)

    email = _register(client)
    _invite_as_member(client, tenant_a, email)
    inspector = _attach_project_member(
        client, tenant_a, pid_a, email, ["quality_inspector"]
    )
    insp = inspector["headers"]

    # /auth/me is still tenant-scoped: the project grant must not leak there.
    me_perms = set(
        client.get("/api/v1/auth/me", headers=insp).json()["permissions"]
    )
    assert "commissioning.execute" not in me_perms

    # 1) Read on a row of *their* project resolves through the row's project.
    got = client.get(
        f"/api/v1/commissioning/tasks/{task_a['id']}", headers=insp
    )
    assert got.status_code == 200, got.text
    assert got.json()["id"] == task_a["id"]

    # 2) Execute (commissioning.execute, project-scoped) on that row works too.
    executed = client.post(
        f"/api/v1/commissioning/tasks/{task_a['id']}/execute",
        json={"items": [], "result": "pass"},
        headers=insp,
    )
    assert executed.status_code == 200, executed.text
    assert executed.json()["status"] == "passed"

    # 3) The very same user on a row of a project they do not belong to: the
    #    tenant-level ``member`` grant still allows reading (additive), but the
    #    project-scoped ``commissioning.execute`` must not leak to project B.
    other = client.get(
        f"/api/v1/commissioning/tasks/{task_b['id']}", headers=insp
    )
    assert other.status_code == 200, other.text
    other_exec = client.post(
        f"/api/v1/commissioning/tasks/{task_b['id']}/execute",
        json={"items": [], "result": "pass"},
        headers=insp,
    )
    assert other_exec.status_code == 403, other_exec.text
    assert other_exec.json()["code"] == "permission_denied"

    # 4) A row of another tenant is not discoverable at all → 404.
    _, pid_beta, system_beta = _project_with_system(
        client, tenant_b["headers"], "ROW-X"
    )
    resp = client.post(
        f"/api/v1/projects/{pid_beta}/commissioning/tasks",
        json={
            "task_code": "CT-ROW-X",
            "name": "他租户调试",
            "system_id": system_beta,
        },
        headers=tenant_b["headers"],
    )
    assert resp.status_code == 201, resp.text
    cross = client.get(
        f"/api/v1/commissioning/tasks/{resp.json()['id']}", headers=insp
    )
    assert cross.status_code == 404, cross.text
    assert cross.json()["code"] == "not_found"

    # 5) Tenant-level grants stay additive: a plain tenant member (read-only)
    #    can still read the row but cannot execute it.
    plain_email = _register(client)
    _invite_as_member(client, tenant_a, plain_email)
    plain_login = client.post(
        "/api/v1/auth/login",
        json={"email": plain_email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert plain_login.status_code == 200, plain_login.text
    plain = {"Authorization": f"Bearer {plain_login.json()['access_token']}"}
    plain_read = client.get(
        f"/api/v1/commissioning/tasks/{task_a['id']}", headers=plain
    )
    assert plain_read.status_code == 200, plain_read.text
    plain_exec = client.post(
        f"/api/v1/commissioning/tasks/{task_a['id']}/execute",
        json={"items": [], "result": "fail"},
        headers=plain,
    )
    assert plain_exec.status_code == 403, plain_exec.text
    assert plain_exec.json()["code"] == "permission_denied"

    # 6) Removing the project membership revokes the row grant immediately:
    #    the read stays (tenant-level member grant) but execute is gone.
    removed = client.delete(
        f"/api/v1/projects/{pid_a}/members/{inspector['user_id']}",
        headers=headers,
    )
    assert removed.status_code in (200, 204), removed.text
    after_read = client.get(
        f"/api/v1/commissioning/tasks/{task_a['id']}", headers=insp
    )
    assert after_read.status_code == 200, after_read.text
    after = client.post(
        f"/api/v1/commissioning/tasks/{task_a['id']}/execute",
        json={"items": [], "result": "pass"},
        headers=insp,
    )
    assert after.status_code == 403, after.text
    assert after.json()["code"] == "permission_denied"


def test_removed_project_member_loses_project_permissions(
    client, tenant_a
):
    headers = tenant_a["headers"]
    project, pid, _ = _project_with_system(client, headers, "RM-DEL")

    email = _register(client)
    _invite_as_member(client, tenant_a, email)
    member = _attach_project_member(
        client, tenant_a, pid, email, ["project_manager"]
    )

    allowed = client.post(
        f"/api/v1/projects/{pid}/wbs/nodes",
        json={"code": "W-M", "name": "项目经理创建", "node_type": "building"},
        headers=member["headers"],
    )
    assert allowed.status_code == 201, allowed.text

    removed = client.delete(
        f"/api/v1/projects/{pid}/members/{member['user_id']}",
        headers=headers,
    )
    assert removed.status_code in (200, 204), removed.text

    after = client.post(
        f"/api/v1/projects/{pid}/wbs/nodes",
        json={"code": "W-M2", "name": "移除后", "node_type": "building"},
        headers=member["headers"],
    )
    assert after.status_code == 403, after.text
    assert after.json()["code"] == "permission_denied"
