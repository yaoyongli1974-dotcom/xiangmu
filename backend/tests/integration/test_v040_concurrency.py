"""Integration: concurrent state transitions resolve to a single winner (409)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


def test_concurrent_reinspection_only_one_wins(client_no_raise, tenant_a):
    client = client_no_raise
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="CONC-Q")
    issue = client.post(
        f"/api/v1/projects/{project['id']}/issues",
        json={"code": "CQ-1", "title": "concurrent", "kind": "issue"},
        headers=headers,
    ).json()
    iid = issue["id"]
    client.post(
        f"/api/v1/issues/{iid}/assign",
        headers=headers,
        json={"assignee_user_id": tenant_a["user_id"]},
    )
    client.post(f"/api/v1/issues/{iid}/rectify/start", headers=headers)
    client.post(
        f"/api/v1/issues/{iid}/rectifications",
        headers=headers,
        json={"description": "done"},
    )

    def reinspect(_):
        return client.post(
            f"/api/v1/issues/{iid}/reinspections",
            headers=headers,
            json={"result": "passed", "opinion": "ok"},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(reinspect, range(2)))
    codes = sorted(r.status_code for r in responses)
    assert codes == [201, 409], [(r.status_code, r.text) for r in responses]
    conflict = next(r for r in responses if r.status_code == 409)
    assert conflict.json()["code"] == "issue_status_conflict"

    detail = client.get(f"/api/v1/issues/{iid}", headers=headers).json()
    assert detail["status"] == "accepted"


def test_concurrent_task_submit_only_one_wins(client_no_raise, tenant_a):
    client = client_no_raise
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="CONC-T")
    task = client.post(
        f"/api/v1/projects/{project['id']}/tasks",
        json={"code": "CT-1", "name": "concurrent"},
        headers=headers,
    ).json()
    client.post(
        f"/api/v1/tasks/{task['id']}/transition",
        headers=headers,
        json={"to_status": "in_progress"},
    )
    record = client.post(
        f"/api/v1/projects/{project['id']}/construction-records",
        headers=headers,
        params={"as_draft": "true"},
        json={
            "record_code": "CT-R1",
            "record_date": "2026-12-01",
            "content": "done",
            "task_id": task["id"],
        },
    ).json()
    client.post(f"/api/v1/construction-records/{record['id']}/submit", headers=headers)
    client.post(f"/api/v1/construction-records/{record['id']}/confirm", headers=headers)

    def submit(_):
        return client.post(f"/api/v1/tasks/{task['id']}/submit", headers=headers)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(submit, range(2)))
    codes = sorted(r.status_code for r in responses)
    assert codes == [200, 409], [(r.status_code, r.text) for r in responses]
    conflict = next(r for r in responses if r.status_code == 409)
    assert conflict.json()["code"] == "task_already_submitted"
