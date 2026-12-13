"""Integration: project participants, milestones and organization members."""

from __future__ import annotations

import pytest
from helpers import create_org, create_project

pytestmark = pytest.mark.integration


def test_project_participants_add_and_remove(client, tenant_a, tenant_b):
    invite = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": tenant_b["email"], "role_codes": ["member"]},
    )
    assert invite.status_code == 201, invite.text

    project = create_project(client, tenant_a["headers"], code="PART-P")
    pid = project["id"]

    # Add a tenant user as project manager.
    added = client.post(
        f"/api/v1/projects/{pid}/participants",
        headers=tenant_a["headers"],
        json={"user_id": tenant_b["user_id"], "role": "manager"},
    )
    assert added.status_code == 201, added.text
    assert added.json()["role"] == "manager"
    assert added.json()["status"] == "active"

    # Add an external collaborator.
    external = client.post(
        f"/api/v1/projects/{pid}/participants",
        headers=tenant_a["headers"],
        json={
            "role": "viewer",
            "external_company": "BuildOrder",
            "external_contact": "Li Si",
        },
    )
    assert external.status_code == 201, external.text
    assert external.json()["external_company"] == "BuildOrder"
    assert external.json()["user_id"] is None

    listed = client.get(
        f"/api/v1/projects/{pid}/participants", headers=tenant_a["headers"]
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 2

    # A participant without user_id and without external identity is invalid.
    invalid = client.post(
        f"/api/v1/projects/{pid}/participants",
        headers=tenant_a["headers"],
        json={"role": "member"},
    )
    assert invalid.status_code == 422

    # Removing a participant is immediate.
    removed = client.delete(
        f"/api/v1/projects/{pid}/participants/{added.json()['id']}",
        headers=tenant_a["headers"],
    )
    assert removed.status_code == 204
    listed = client.get(
        f"/api/v1/projects/{pid}/participants", headers=tenant_a["headers"]
    )
    assert len(listed.json()) == 1


def test_duplicate_participant_rejected(client, tenant_a, tenant_b):
    invite = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": tenant_b["email"], "role_codes": ["member"]},
    )
    assert invite.status_code == 201
    project = create_project(client, tenant_a["headers"], code="PART-P2")
    pid = project["id"]
    payload = {"user_id": tenant_b["user_id"], "role": "tech"}
    assert client.post(
        f"/api/v1/projects/{pid}/participants", headers=tenant_a["headers"], json=payload
    ).status_code == 201
    dup = client.post(
        f"/api/v1/projects/{pid}/participants", headers=tenant_a["headers"], json=payload
    )
    assert dup.status_code == 409


def test_project_milestones(client, tenant_a):
    project = create_project(client, tenant_a["headers"], code="MIL-P")
    pid = project["id"]

    m1 = client.post(
        f"/api/v1/projects/{pid}/milestones",
        headers=tenant_a["headers"],
        json={"code": "MS-01", "name": "Foundation", "target_date": "2026-02-01"},
    )
    assert m1.status_code == 201, m1.text
    assert m1.json()["progress"] == 0

    listed = client.get(
        f"/api/v1/projects/{pid}/milestones", headers=tenant_a["headers"]
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    updated = client.patch(
        f"/api/v1/projects/{pid}/milestones/{m1.json()['id']}",
        headers=tenant_a["headers"],
        json={"progress": 60, "actual_date": "2026-01-15"},
    )
    assert updated.status_code == 200
    assert updated.json()["progress"] == 60

    # progress out of range.
    bad = client.patch(
        f"/api/v1/projects/{pid}/milestones/{m1.json()['id']}",
        headers=tenant_a["headers"],
        json={"progress": 120},
    )
    assert bad.status_code == 422


def test_organization_positions_and_members(client, tenant_a, tenant_b):
    org = create_org(client, tenant_a["headers"], code="HQ", name="Headquarters")
    invite = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": tenant_b["email"], "role_codes": ["member"]},
    )
    assert invite.status_code == 201, invite.text

    # Create a position under the org.
    pos = client.post(
        "/api/v1/organizations/departments/positions",
        headers=tenant_a["headers"],
        json={"code": "PM", "name": "Project Manager", "org_id": org["id"]},
    )
    assert pos.status_code == 201, pos.text

    positions = client.get(
        "/api/v1/organizations/departments/positions", headers=tenant_a["headers"]
    )
    assert positions.status_code == 200
    assert positions.json()[0]["code"] == "PM"

    # Add a tenant member with the position.
    member = client.post(
        "/api/v1/organizations/members",
        headers=tenant_a["headers"],
        json={
            "user_id": tenant_b["user_id"],
            "org_id": org["id"],
            "position_id": pos.json()["id"],
            "employee_no": "E-100",
            "title": "Lead",
        },
    )
    assert member.status_code == 201, member.text
    assert member.json()["position_name"] == "Project Manager"
    assert member.json()["status"] == "active"

    # Duplicate member (tenant+user unique).
    dup = client.post(
        "/api/v1/organizations/members",
        headers=tenant_a["headers"],
        json={"user_id": tenant_b["user_id"], "org_id": org["id"]},
    )
    assert dup.status_code == 409

    members = client.get(
        "/api/v1/organizations/members", headers=tenant_a["headers"]
    )
    assert members.status_code == 200
    assert len(members.json()) == 1

    # Disable the member.
    disabled = client.patch(
        f"/api/v1/organizations/members/{member.json()['id']}",
        headers=tenant_a["headers"],
        json={"status": "disabled"},
    )
    assert disabled.status_code == 200
    assert disabled.json()["status"] == "disabled"


def test_organization_member_must_be_tenant_member(client, tenant_a, tenant_b):
    org = create_org(client, tenant_a["headers"], code="HQ2", name="HQ2")
    # tenant_b has not been invited to tenant_a -> adding them must fail.
    resp = client.post(
        "/api/v1/organizations/members",
        headers=tenant_a["headers"],
        json={"user_id": tenant_b["user_id"], "org_id": org["id"]},
    )
    assert resp.status_code == 422


def test_workbench_summary(client, tenant_a):
    project = create_project(client, tenant_a["headers"], code="WB-P")
    pid = project["id"]

    # One task with a past due date (overdue).
    client.post(
        f"/api/v1/projects/{pid}/tasks",
        headers=tenant_a["headers"],
        json={"code": "WB-OV", "name": "overdue", "due_date": "2020-01-01"},
    )

    summary = client.get("/api/v1/workbench/summary", headers=tenant_a["headers"])
    assert summary.status_code == 200
    data = summary.json()
    assert data["total_projects"] == 1
    assert data["draft_projects"] == 1
    assert data["overdue_tasks"] == 1
    assert data["recent_projects"][0]["code"] == "WB-P"
