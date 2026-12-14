"""Integration: v0.4 quality-issue rectification / reinspection closed loop."""

from __future__ import annotations

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


def _issue(client, headers, project_id, code="Q-001", **kwargs):
    resp = client.post(
        f"/api/v1/projects/{project_id}/issues",
        json={"code": code, "title": "Panel not grounded", "kind": "issue", **kwargs},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _to_rectifying(client, headers, project_id):
    issue = _issue(client, headers, project_id)
    iid = issue["id"]
    assigned = client.post(
        f"/api/v1/issues/{iid}/assign",
        headers=headers,
        json={"assignee_user_id": issue["creator_user_id"], "rectification_deadline": "2030-01-01"},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["status"] == "assigned"
    started = client.post(f"/api/v1/issues/{iid}/rectify/start", headers=headers)
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "rectifying"
    return iid


def test_quality_full_closed_loop(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="Q-P1")
    issue = _issue(client, headers, project["id"], issue_type="installation", severity="high")
    iid = issue["id"]
    assert issue["status"] == "open"
    assert issue["reported_by_user_id"] == tenant_a["user_id"]

    # Cannot reinspect before any rectification.
    premature = client.post(
        f"/api/v1/issues/{iid}/reinspections",
        headers=headers,
        json={"result": "passed"},
    )
    assert premature.status_code == 422

    assign = client.post(
        f"/api/v1/issues/{iid}/assign",
        headers=headers,
        json={"assignee_user_id": tenant_a["user_id"], "rectification_deadline": "2030-01-01"},
    )
    assert assign.status_code == 200, assign.text
    assert assign.json()["assignee_user_id"] == tenant_a["user_id"]

    start = client.post(f"/api/v1/issues/{iid}/rectify/start", headers=headers)
    assert start.status_code == 200

    sub = client.post(
        f"/api/v1/issues/{iid}/rectifications",
        headers=headers,
        json={"description": "Re-bonded grounding conductor", "evidence_note": "photo-1"},
    )
    assert sub.status_code == 201, sub.text
    assert sub.json()["status"] == "submitted_for_reinspection"
    assert sub.json()["current_rectification_id"] is not None

    rects = client.get(f"/api/v1/issues/{iid}/rectifications", headers=headers)
    assert rects.status_code == 200
    assert len(rects.json()) == 1
    assert rects.json()[0]["seq"] == 1

    # Rejection requires a reason.
    no_reason = client.post(
        f"/api/v1/issues/{iid}/reinspections",
        headers=headers,
        json={"result": "rejected"},
    )
    assert no_reason.status_code == 422
    assert no_reason.json()["code"] == "reinspection_reject_reason_required"

    rejected = client.post(
        f"/api/v1/issues/{iid}/reinspections",
        headers=headers,
        json={"result": "rejected", "reject_reason": "resistance still too high"},
    )
    assert rejected.status_code == 201, rejected.text
    assert rejected.json()["status"] == "rejected"

    # Rejected -> resubmit a second rectification (history preserved).
    resub = client.post(
        f"/api/v1/issues/{iid}/rectifications",
        headers=headers,
        json={"description": "Added supplementary ground rod"},
    )
    assert resub.status_code == 201, resub.text
    rects = client.get(f"/api/v1/issues/{iid}/rectifications", headers=headers).json()
    assert [r["seq"] for r in rects] == [1, 2]

    # Accept only after a passed reinspection.
    too_early = client.post(f"/api/v1/issues/{iid}/accept", headers=headers, json={})
    assert too_early.status_code == 422

    passed = client.post(
        f"/api/v1/issues/{iid}/reinspections",
        headers=headers,
        json={"result": "passed", "opinion": "resistance within spec"},
    )
    assert passed.status_code == 201, passed.text
    assert passed.json()["status"] == "accepted"

    reinspections = client.get(f"/api/v1/issues/{iid}/reinspections", headers=headers).json()
    assert [r["result"] for r in reinspections] == ["rejected", "passed"]

    closed = client.post(
        f"/api/v1/issues/{iid}/accept",
        headers=headers,
        json={"acceptance_result": "accepted by QA", "reason": "verified on site"},
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "closed"
    assert closed.json()["closed_date"] is not None

    # Closed issues are immutable through the normal update path.
    patch = client.patch(
        f"/api/v1/issues/{iid}", headers=headers, json={"title": "hijack"}
    )
    assert patch.status_code == 422
    assert patch.json()["code"] == "issue_closed_immutable"

    # Reopen requires a reason and authorization.
    no_reason_reopen = client.post(
        f"/api/v1/issues/{iid}/reopen", headers=headers, json={"reason": ""}
    )
    assert no_reason_reopen.status_code == 422
    reopened = client.post(
        f"/api/v1/issues/{iid}/reopen", headers=headers, json={"reason": "rework found"}
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["status"] == "open"
    assert reopened.json()["closed_date"] is None
    assert reopened.json()["acceptance_result"] is None

    history = client.get(f"/api/v1/issues/{iid}/history", headers=headers).json()
    pairs = [(h["from_status"], h["to_status"]) for h in history]
    assert (None, "open") in pairs
    assert ("open", "assigned") in pairs
    assert ("submitted_for_reinspection", "rejected") in pairs
    assert ("submitted_for_reinspection", "accepted") in pairs
    assert ("accepted", "closed") in pairs
    assert ("closed", "open") in pairs


def test_quality_issue_isolation(client, tenant_a, tenant_b):
    project = create_project(client, tenant_a["headers"], code="Q-ISO")
    iid = _to_rectifying(client, tenant_a["headers"], project["id"])
    assert client.get(f"/api/v1/issues/{iid}", headers=tenant_b["headers"]).status_code == 404
    assert (
        client.post(
            f"/api/v1/issues/{iid}/assign",
            headers=tenant_b["headers"],
            json={"assignee_user_id": tenant_b["user_id"]},
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/issues/{iid}/rectifications", headers=tenant_b["headers"]
        ).status_code
        == 404
    )
