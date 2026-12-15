"""v0.2.0 audit coverage: business actions produce append-only audit events."""

from __future__ import annotations

import pytest
from helpers import create_project
from sqlalchemy import text

pytestmark = pytest.mark.integration


def _audit_actions(admin_engine, resource_id):
    with admin_engine.begin() as conn:
        return set(
            conn.execute(
                text("SELECT action FROM audit_events WHERE resource_id = :r"),
                {"r": resource_id},
            ).scalars()
        )


def _active_project(client, tenant, code="AU-P"):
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


def test_project_transition_audited(client, tenant_a, admin_engine):
    project = _active_project(client, tenant_a, code="AU-T1")
    pid = project["id"]
    resp = client.post(
        f"/api/v1/projects/{pid}/transition",
        headers=tenant_a["headers"],
        json={"to_status": "completed"},
    )
    assert resp.status_code == 200, resp.text
    actions = _audit_actions(admin_engine, pid)
    assert "project.create" in actions
    assert "project.status.change" in actions


def test_project_archive_audited(client, tenant_a, admin_engine):
    project = _active_project(client, tenant_a, code="AU-T2")
    pid = project["id"]
    client.post(
        f"/api/v1/projects/{pid}/transition",
        headers=tenant_a["headers"],
        json={"to_status": "completed"},
    )
    client.post(
        f"/api/v1/projects/{pid}/transition",
        headers=tenant_a["headers"],
        json={"to_status": "archived"},
    )
    assert "project.archive" in _audit_actions(admin_engine, pid)


def test_participant_add_audited(client, tenant_a, tenant_b, admin_engine):
    client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": tenant_b["email"], "role_codes": ["member"]},
    )
    project = create_project(client, tenant_a["headers"], code="AU-T3")
    resp = client.post(
        f"/api/v1/projects/{project['id']}/participants",
        headers=tenant_a["headers"],
        json={"user_id": tenant_b["user_id"], "role": "manager"},
    )
    assert resp.status_code == 201, resp.text
    assert "project.participant.add" in _audit_actions(admin_engine, resp.json()["id"])


def test_milestone_audited(client, tenant_a, admin_engine):
    project = create_project(client, tenant_a["headers"], code="AU-T4")
    resp = client.post(
        f"/api/v1/projects/{project['id']}/milestones",
        headers=tenant_a["headers"],
        json={"code": "M1", "name": "Kickoff"},
    )
    assert resp.status_code == 201, resp.text
    assert "project.milestone.create" in _audit_actions(admin_engine, resp.json()["id"])


def test_task_lifecycle_audited(client, tenant_a, admin_engine):
    project = _active_project(client, tenant_a, code="AU-T5")
    created = client.post(
        f"/api/v1/projects/{project['id']}/tasks",
        headers=tenant_a["headers"],
        json={"code": "TT", "name": "Task"},
    )
    assert created.status_code == 201, created.text
    tid = created.json()["id"]
    client.post(
        f"/api/v1/tasks/{tid}/transition",
        headers=tenant_a["headers"],
        json={"to_status": "in_progress"},
    )
    actions = _audit_actions(admin_engine, tid)
    assert "task.create" in actions
    assert "task.status.change" in actions


def test_issue_lifecycle_audited(client, tenant_a, admin_engine):
    project = _active_project(client, tenant_a, code="AU-T6")
    created = client.post(
        f"/api/v1/projects/{project['id']}/issues",
        headers=tenant_a["headers"],
        # kind='risk': the legacy lifecycle (and its audit trail) is exercised
        # through the generic transition endpoint; quality issues use the
        # dedicated rectification/reinspection endpoints.
        json={"code": "II", "title": "Issue", "kind": "risk"},
    )
    assert created.status_code == 201, created.text
    iid = created.json()["id"]
    client.post(
        f"/api/v1/issues/{iid}/transition",
        headers=tenant_a["headers"],
        json={"to_status": "in_progress"},
    )
    actions = _audit_actions(admin_engine, iid)
    assert "issue.create" in actions
    assert "issue.status.change" in actions


def test_org_position_and_member_audited(client, tenant_a, admin_engine):
    org = client.post(
        "/api/v1/organizations",
        headers=tenant_a["headers"],
        json={"code": "AUD-ORG", "name": "Audit Org"},
    )
    assert org.status_code == 201, org.text
    pos = client.post(
        "/api/v1/organizations/departments/positions",
        headers=tenant_a["headers"],
        json={"org_id": org.json()["id"], "code": "ENG", "name": "Engineer"},
    )
    assert pos.status_code == 201, pos.text
    assert "org.position.create" in _audit_actions(admin_engine, pos.json()["id"])

    member = client.post(
        "/api/v1/organizations/members",
        headers=tenant_a["headers"],
        json={"user_id": tenant_a["user_id"], "org_id": org.json()["id"]},
    )
    assert member.status_code == 201, member.text
    assert "org.member.add" in _audit_actions(admin_engine, member.json()["id"])
