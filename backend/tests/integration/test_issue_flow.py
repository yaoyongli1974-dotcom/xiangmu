"""Integration: project issue and risk workflow."""

from __future__ import annotations

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


def _make_project(client, headers, code="ISSUE-P"):
    return create_project(client, headers, code=code, name="Issue Project")


def _make_issue(client, headers, project_id, code="IS-001", title="Cable damage", kind="risk",
        **kwargs):
    payload = {"code": code, "title": title, "kind": kind, **kwargs}
    resp = client.post(
        f"/api/v1/projects/{project_id}/issues", json=payload, headers=headers
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_create_and_list_issues(client, tenant_a):
    project = _make_project(client, tenant_a["headers"])
    issue = _make_issue(client, tenant_a["headers"], project["id"])
    assert issue["status"] == "open"
    assert issue["kind"] == "risk"

    listed = client.get(
        f"/api/v1/projects/{project['id']}/issues", headers=tenant_a["headers"]
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    detail = client.get(f"/api/v1/issues/{issue['id']}", headers=tenant_a["headers"])
    assert detail.status_code == 200
    assert detail.json()["code"] == "IS-001"


def test_issue_lifecycle_and_comments(client, tenant_a):
    project = _make_project(client, tenant_a["headers"])
    issue = _make_issue(client, tenant_a["headers"], project["id"])

    # open -> in_progress -> resolved -> closed.
    assert client.post(
        f"/api/v1/issues/{issue['id']}/transition",
        json={"to_status": "in_progress"},
        headers=tenant_a["headers"],
    ).json()["status"] == "in_progress"

    resolved = client.post(
        f"/api/v1/issues/{issue['id']}/transition",
        json={"to_status": "resolved", "solution": "replaced damaged cable"},
        headers=tenant_a["headers"],
    )
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["solution"] == "replaced damaged cable"
    assert resolved.json()["resolved_date"] is not None

    closed = client.post(
        f"/api/v1/issues/{issue['id']}/transition",
        json={"to_status": "closed"},
        headers=tenant_a["headers"],
    )
    assert closed.json()["status"] == "closed"
    assert closed.json()["closed_date"] is not None

    # Illegal transition resolved -> in_progress.
    illegal = client.post(
        f"/api/v1/issues/{issue['id']}/transition",
        json={"to_status": "in_progress"},
        headers=tenant_a["headers"],
    )
    assert illegal.status_code == 422

    # Closed issue can be reopened.
    reopened = client.post(
        f"/api/v1/issues/{issue['id']}/transition",
        json={"to_status": "open", "reason": "reoccurrence"},
        headers=tenant_a["headers"],
    )
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "open"

    # Add comments.
    comment = client.post(
        f"/api/v1/issues/{issue['id']}/comments",
        json={"content": "inspected on site"},
        headers=tenant_a["headers"],
    )
    assert comment.status_code == 201, comment.text

    # History reflects the transitions.
    history = client.get(
        f"/api/v1/issues/{issue['id']}/history", headers=tenant_a["headers"]
    )
    assert history.status_code == 200
    transitions = [(h["from_status"], h["to_status"]) for h in history.json()]
    assert (None, "open") in transitions
    assert ("open", "in_progress") in transitions
    assert ("in_progress", "resolved") in transitions
    assert ("resolved", "closed") in transitions
    assert ("closed", "open") in transitions


def test_issue_filters_and_overdue(client, tenant_a):
    project = _make_project(client, tenant_a["headers"])
    _make_issue(client, tenant_a["headers"], project["id"], code="IS-A", severity="critical")
    _make_issue(
        client,
        tenant_a["headers"],
        project["id"],
        code="IS-B",
        kind="risk",
        severity="high",
        due_date="2020-01-01",
    )

    all_issues = client.get(
        f"/api/v1/projects/{project['id']}/issues", headers=tenant_a["headers"]
    )
    assert len(all_issues.json()) == 2

    risks = client.get(
        f"/api/v1/projects/{project['id']}/issues",
        headers=tenant_a["headers"],
        params={"kind": "risk"},
    )
    assert {r["code"] for r in risks.json()} == {"IS-A", "IS-B"}

    critical = client.get(
        f"/api/v1/projects/{project['id']}/issues",
        headers=tenant_a["headers"],
        params={"severity": "critical"},
    )
    assert len(critical.json()) == 1
    assert critical.json()[0]["code"] == "IS-A"

    # Workbench surfaces the overdue risk.
    workbench = client.get("/api/v1/workbench/summary", headers=tenant_a["headers"])
    assert workbench.json()["overdue_issues"] == 1


def test_issue_validation(client, tenant_a):
    project = _make_project(client, tenant_a["headers"])
    # Missing title -> 422.
    bad = client.post(
        f"/api/v1/projects/{project['id']}/issues",
        json={"code": "IS-X"},
        headers=tenant_a["headers"],
    )
    assert bad.status_code == 422
    # Duplicate code -> 409.
    _make_issue(client, tenant_a["headers"], project["id"], code="IS-UNIQ")
    dup = client.post(
        f"/api/v1/projects/{project['id']}/issues",
        json={"code": "IS-UNIQ", "title": "dup"},
        headers=tenant_a["headers"],
    )
    assert dup.status_code == 409
