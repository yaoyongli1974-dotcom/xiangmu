"""Integration: project task workflow (create, assign, progress, lifecycle)."""

from __future__ import annotations

import uuid

import pytest
from helpers import create_org, create_project

pytestmark = pytest.mark.integration


def _make_active_project(client, headers, code="TASK-P"):
    project = create_project(client, headers, code=code, name="Task Project")
    pid = project["id"]
    for target in ("planned", "active"):
        resp = client.post(
            f"/api/v1/projects/{pid}/transition",
            json={"to_status": target},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
    return project


def _make_task(client, headers, project_id, code="T-001", name="Foundation", **kwargs):
    payload = {"code": code, "name": name, **kwargs}
    resp = client.post(
        f"/api/v1/projects/{project_id}/tasks", json=payload, headers=headers
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_create_and_list_tasks(client, tenant_a):
    project = _make_active_project(client, tenant_a["headers"])
    task = _make_task(client, tenant_a["headers"], project["id"])
    assert task["status"] == "todo"
    assert task["progress"] == 0

    listed = client.get(
        f"/api/v1/projects/{project['id']}/tasks", headers=tenant_a["headers"]
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    detail = client.get(f"/api/v1/tasks/{task['id']}", headers=tenant_a["headers"])
    assert detail.status_code == 200
    assert detail.json()["code"] == "T-001"


def test_task_progress_validation_and_completion(client, tenant_a):
    project = _make_active_project(client, tenant_a["headers"])
    task = _make_task(client, tenant_a["headers"], project["id"])

    # progress must be 0-100.
    bad = client.patch(
        f"/api/v1/tasks/{task['id']}", json={"progress": 150}, headers=tenant_a["headers"]
    )
    assert bad.status_code == 422

    updated = client.patch(
        f"/api/v1/tasks/{task['id']}", json={"progress": 40}, headers=tenant_a["headers"]
    )
    assert updated.status_code == 200
    assert updated.json()["progress"] == 40
    assert updated.json()["status"] == "todo"

    # progress 100 auto-completes the task (domain-enforced consistency).
    completed = client.patch(
        f"/api/v1/tasks/{task['id']}", json={"progress": 100}, headers=tenant_a["headers"]
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"
    assert completed.json()["progress"] == 100
    assert completed.json()["completed_date"] is not None

    # A completed task cannot drop below 100%.
    reopen = client.patch(
        f"/api/v1/tasks/{task['id']}", json={"progress": 50}, headers=tenant_a["headers"]
    )
    assert reopen.status_code == 422

    # A completed task can be reopened to todo (resets progress to 0).
    reopened = client.post(
        f"/api/v1/tasks/{task['id']}/transition",
        json={"to_status": "todo", "reason": "rework"},
        headers=tenant_a["headers"],
    )
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "todo"
    assert reopened.json()["progress"] == 0


def test_task_lifecycle_and_block(client, tenant_a):
    project = _make_active_project(client, tenant_a["headers"])
    task = _make_task(client, tenant_a["headers"], project["id"])

    # todo -> in_progress -> blocked -> in_progress -> completed.
    assert client.post(
        f"/api/v1/tasks/{task['id']}/transition",
        json={"to_status": "in_progress"},
        headers=tenant_a["headers"],
    ).json()["status"] == "in_progress"

    blocked = client.post(
        f"/api/v1/tasks/{task['id']}/transition",
        json={"to_status": "blocked", "reason": "waiting material"},
        headers=tenant_a["headers"],
    )
    assert blocked.json()["status"] == "blocked"
    assert blocked.json()["blocked_reason"] == "waiting material"

    assert client.post(
        f"/api/v1/tasks/{task['id']}/transition",
        json={"to_status": "in_progress"},
        headers=tenant_a["headers"],
    ).json()["status"] == "in_progress"

    done = client.post(
        f"/api/v1/tasks/{task['id']}/transition",
        json={"to_status": "completed"},
        headers=tenant_a["headers"],
    )
    assert done.json()["status"] == "completed"

    # Illegal transition blocked -> completed.
    history = client.get(
        f"/api/v1/tasks/{task['id']}/history", headers=tenant_a["headers"]
    )
    assert history.status_code == 200
    transitions = [(h["from_status"], h["to_status"]) for h in history.json()]
    assert (None, "todo") in transitions
    assert ("in_progress", "blocked") in transitions
    assert ("blocked", "in_progress") in transitions
    assert ("in_progress", "completed") in transitions


def test_task_dependency_blocks_completion(client, tenant_a):
    project = _make_active_project(client, tenant_a["headers"])
    dep = _make_task(client, tenant_a["headers"], project["id"], code="T-DEP")
    task = _make_task(
        client,
        tenant_a["headers"],
        project["id"],
        code="T-WAIT",
        dependencies=[dep["id"]],
    )
    assert task["dependencies"] == [dep["id"]]

    # Cannot complete a task while an uncompleted dependency exists.
    resp = client.post(
        f"/api/v1/tasks/{task['id']}/transition",
        json={"to_status": "completed"},
        headers=tenant_a["headers"],
    )
    assert resp.status_code == 422
    assert "dependenc" in resp.json()["message"]

    # Complete the dependency, then the dependent task can complete.
    assert client.post(
        f"/api/v1/tasks/{dep['id']}/transition",
        json={"to_status": "completed"},
        headers=tenant_a["headers"],
    ).status_code == 200
    done = client.post(
        f"/api/v1/tasks/{task['id']}/transition",
        json={"to_status": "completed"},
        headers=tenant_a["headers"],
    )
    assert done.status_code == 200
    assert done.json()["status"] == "completed"


def test_task_dependency_self_cycle_rejected_at_service_layer(client, tenant_a, runtime_engine):
    """The dependency graph guard rejects cycles at the service layer.

    Cycles cannot be produced through the public create endpoint (a new task has
    no dependents yet), so this exercises ``_has_cycle`` directly against a real
    database session rather than fabricating an unreachable HTTP path.
    """
    from sqlalchemy.orm import sessionmaker

    from app.modules.tasks import service as task_service
    from helpers import set_tenant_context

    project = _make_active_project(client, tenant_a["headers"])
    a = _make_task(client, tenant_a["headers"], project["id"], code="CY-A")
    b = _make_task(
        client, tenant_a["headers"], project["id"], code="CY-B", dependencies=[a["id"]]
    )

    Session = sessionmaker(bind=runtime_engine, expire_on_commit=False)
    with Session() as session:
        with session.begin():
            set_tenant_context(session, tenant_a["tenant_id"])
            # b depends on a: adding a -> b would close a cycle.
            assert task_service._has_cycle(
                session, tenant_a["tenant_id"], uuid.UUID(a["id"]), uuid.UUID(b["id"])
            )
            # a depending on an unrelated new task is fine.
            assert not task_service._has_cycle(
                session, tenant_a["tenant_id"], uuid.UUID(a["id"]), uuid.uuid4()
            )



def test_task_assignment_flow(client, tenant_a, tenant_b):
    invite = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": tenant_b["email"], "role_codes": ["member"]},
    )
    assert invite.status_code == 201, invite.text

    project = _make_active_project(client, tenant_a["headers"])
    task = _make_task(client, tenant_a["headers"], project["id"])

    # Assign a tenant member as assignee.
    assigned = client.post(
        f"/api/v1/tasks/{task['id']}/assignments",
        json={"user_id": tenant_b["user_id"], "role": "assignee"},
        headers=tenant_a["headers"],
    )
    assert assigned.status_code == 201, assigned.text

    # The assignee can be set directly via task update too.
    reassigned = client.patch(
        f"/api/v1/tasks/{task['id']}",
        json={"assignee_user_id": tenant_b["user_id"]},
        headers=tenant_a["headers"],
    )
    assert reassigned.status_code == 200
    assert reassigned.json()["assignee_user_id"] == tenant_b["user_id"]

    # Assigning a non-tenant user must be rejected.
    foreign = client.post(
        f"/api/v1/tasks/{task['id']}/assignments",
        json={"user_id": "00000000-0000-0000-0000-000000000000", "role": "assignee"},
        headers=tenant_a["headers"],
    )
    assert foreign.status_code in (404, 422)


def test_overdue_task_identification_in_workbench(client, tenant_a):
    project = _make_active_project(client, tenant_a["headers"])
    # Overdue task: due_date in the past, still open.
    overdue = client.post(
        f"/api/v1/projects/{project['id']}/tasks",
        json={"code": "T-OV", "name": "Overdue", "due_date": "2020-01-01"},
        headers=tenant_a["headers"],
    )
    assert overdue.status_code == 201, overdue.text

    workbench = client.get("/api/v1/workbench/summary", headers=tenant_a["headers"])
    assert workbench.status_code == 200
    assert workbench.json()["overdue_tasks"] == 1
