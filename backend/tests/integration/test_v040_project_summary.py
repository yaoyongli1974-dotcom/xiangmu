"""Integration: project-scoped workbench statistics from real rows."""

from __future__ import annotations

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


def _task(client, headers, project_id, code, status="todo"):
    task = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        json={"code": code, "name": code},
        headers=headers,
    ).json()
    if status == "in_progress":
        client.post(
            f"/api/v1/tasks/{task['id']}/transition",
            headers=headers,
            json={"to_status": "in_progress"},
        )
    elif status == "completed":
        client.post(
            f"/api/v1/tasks/{task['id']}/transition",
            headers=headers,
            json={"to_status": "completed"},
        )
    return task


def _issue(client, headers, project_id, code):
    return client.post(
        f"/api/v1/projects/{project_id}/issues",
        json={"code": code, "title": code, "kind": "issue"},
        headers=headers,
    ).json()


def test_project_summary_counts(client, tenant_a, tenant_b):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="SUM-P")
    pid = project["id"]
    _task(client, headers, pid, "T-TODO", "todo")
    _task(client, headers, pid, "T-DOING", "in_progress")
    _task(client, headers, pid, "T-DONE", "completed")

    doing = _issue(client, headers, pid, "I-DOING")
    client.post(
        f"/api/v1/issues/{doing['id']}/assign",
        headers=headers,
        json={"assignee_user_id": tenant_a["user_id"], "rectification_deadline": "2020-01-01"},
    )
    client.post(f"/api/v1/issues/{doing['id']}/rectify/start", headers=headers)
    client.post(
        f"/api/v1/issues/{doing['id']}/rectifications",
        headers=headers,
        json={"description": "fixed"},
    )
    client.post(
        f"/api/v1/issues/{doing['id']}/reinspections",
        headers=headers,
        json={"result": "passed"},
    )
    client.post(f"/api/v1/issues/{doing['id']}/accept", headers=headers, json={})

    waiting = _issue(client, headers, pid, "I-WAIT")
    client.post(
        f"/api/v1/issues/{waiting['id']}/assign",
        headers=headers,
        json={"assignee_user_id": tenant_a["user_id"], "rectification_deadline": "2020-01-01"},
    )

    summary = client.get(f"/api/v1/workbench/projects/{pid}", headers=headers)
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["tasks"] == {
        "total": 3,
        "pending": 1,
        "in_progress": 1,
        "submitted_for_review": 0,
        "completed": 1,
        "cancelled": 0,
        "overdue": 0,
    }
    assert body["issues"]["total"] == 2
    assert body["issues"]["awaiting_rectification"] == 1
    assert body["issues"]["awaiting_reinspection"] == 0
    assert body["issues"]["accepted"] == 0
    assert body["issues"]["closed"] == 1
    assert body["issues"]["overdue_rectification"] == 1

    # Another tenant cannot read this project's summary.
    denied = client.get(f"/api/v1/workbench/projects/{pid}", headers=tenant_b["headers"])
    assert denied.status_code == 404
