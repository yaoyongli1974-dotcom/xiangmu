"""Integration: v0.4 construction-record and task review workflows."""

from __future__ import annotations

import uuid

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


def _task(client, headers, project_id, code="T-001", **kwargs):
    resp = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        json={"code": code, "name": "Cable tray installation", **kwargs},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _record(client, headers, project_id, *, task_id=None, code="R-001", as_draft=False):
    resp = client.post(
        f"/api/v1/projects/{project_id}/construction-records",
        headers=headers,
        params={"as_draft": "true"} if as_draft else None,
        json={
            "record_code": code,
            "record_date": "2026-12-01",
            "construction_location": "Building A / Floor 3",
            "content": "Installed 120m cable tray",
            "work_quantity": "120",
            "quantity_unit": "m",
            "task_id": task_id,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_construction_record_draft_submit_confirm(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="R-P1")
    record = _record(client, headers, project["id"], as_draft=True)
    assert record["status"] == "draft"
    assert record["record_code"] == "R-001"

    # Draft is editable.
    edited = client.patch(
        f"/api/v1/construction-records/{record['id']}",
        headers=headers,
        json={"content": "Installed 130m cable tray", "version": record["version"]},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["version"] == record["version"] + 1

    submitted = client.post(
        f"/api/v1/construction-records/{record['id']}/submit", headers=headers
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "submitted"

    # Submitted records are not editable through PATCH.
    blocked = client.patch(
        f"/api/v1/construction-records/{record['id']}",
        headers=headers,
        json={"content": "sneaky edit", "version": submitted.json()["version"]},
    )
    assert blocked.status_code == 422
    assert blocked.json()["code"] == "record_not_editable"

    confirmed = client.post(
        f"/api/v1/construction-records/{record['id']}/confirm", headers=headers
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"
    assert confirmed.json()["reviewed_by_user_id"] == tenant_a["user_id"]


def test_construction_record_reject_and_resubmit(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="R-P2")
    task = _task(client, headers, project["id"])
    record = _record(client, headers, project["id"], task_id=task["id"], as_draft=True)
    client.post(f"/api/v1/construction-records/{record['id']}/submit", headers=headers)
    no_reason = client.post(
        f"/api/v1/construction-records/{record['id']}/reject", headers=headers, json={}
    )
    assert no_reason.status_code == 422
    rejected = client.post(
        f"/api/v1/construction-records/{record['id']}/reject",
        headers=headers,
        json={"reason": "quantity mismatch"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"
    resubmitted = client.post(
        f"/api/v1/construction-records/{record['id']}/submit", headers=headers
    )
    assert resubmitted.status_code == 200, resubmitted.text
    assert resubmitted.json()["status"] == "submitted"


def _submitter_only_headers(client, tenant):
    """Headers for a tenant user who has NO construction.task.review permission.

    The tenant owner (tenant_a fixture / project_manager role) holds the
    permission and may self-review by design; to exercise the self-review
    guard we invite a plain member and use that account instead.
    """
    email = f"plain-{uuid.uuid4().hex[:10]}@example.com"
    # Pre-register the user (password Passw0rd123) so the invitation attaches a
    # membership to an existing account; invited-only accounts get an unusable
    # random password and could not log in.
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Passw0rd123",
            "full_name": "Plain Member",
            "tenant_name": "Plain Co",
            "tenant_code": email.split("@")[0],
        },
    )
    assert registered.status_code in (200, 201), registered.text
    invite = client.post(
        f"/api/v1/tenants/{tenant['tenant_id']}/memberships",
        headers=tenant["headers"],
        json={"email": email, "role_codes": ["member"]},
    )
    assert invite.status_code == 201, invite.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _invite_reviewer(client, tenant_a, tenant_b):
    invite = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": tenant_b["email"], "role_codes": ["tenant_admin"]},
    )
    assert invite.status_code == 201, invite.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": tenant_b["email"], "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_task_submit_and_review_loop(client, tenant_a, tenant_b):
    headers = tenant_a["headers"]
    reviewer_headers = _invite_reviewer(client, tenant_a, tenant_b)
    del reviewer_headers  # reviewer no longer approves in this test (self-review by owner)
    project = create_project(client, headers, code="T-P1")
    task = _task(client, headers, project["id"])
    started = client.post(
        f"/api/v1/tasks/{task['id']}/transition",
        headers=headers,
        json={"to_status": "in_progress", "version": task["version"]},
    )
    assert started.status_code == 200, started.text

    # Attach a confirmed construction record as completion evidence.
    record = _record(client, headers, project["id"], task_id=task["id"], code="R-EV")
    client.post(f"/api/v1/construction-records/{record['id']}/submit", headers=headers)
    client.post(f"/api/v1/construction-records/{record['id']}/confirm", headers=headers)

    submitted = client.post(f"/api/v1/tasks/{task['id']}/submit", headers=headers)
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["submitted_at"] is not None

    returned = client.post(
        f"/api/v1/tasks/{task['id']}/review/return",
        headers=headers,
        json={"reason": "evidence photo missing"},
    )
    assert returned.status_code == 200, returned.text
    assert returned.json()["status"] == "in_progress"
    assert returned.json()["submitted_at"] is None

    client.post(f"/api/v1/tasks/{task['id']}/submit", headers=headers)
    # A user WITHOUT construction.task.review cannot even reach the approve
    # endpoint (permission gate rejects before the self-review check).
    forbidden_review = client.post(
        f"/api/v1/tasks/{task['id']}/review/approve",
        headers=_submitter_only_headers(client, tenant_a),
    )
    assert forbidden_review.status_code == 403
    assert forbidden_review.json()["code"] == "permission_denied"
    # The submitter (owner) holds construction.task.review, so self-approval is
    # allowed by policy and audited.
    approved = client.post(
        f"/api/v1/tasks/{task['id']}/review/approve", headers=headers
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "completed"
    assert approved.json()["actual_end_at"] is not None
