"""v0.5.0 concurrency and cross-project integrity regressions (P0 race gates)."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

pytestmark = pytest.mark.integration


def _project(client, headers, code):
    created = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"code": code, "name": f"Race {code}", "status": "active"},
    )
    assert created.status_code == 201, created.text
    return created.json()


def _wbs(client, headers, project_id, code, name, parent_id=None):
    payload = {"code": code, "name": name, "node_type": "work_package"}
    if parent_id:
        payload["parent_id"] = parent_id
    created = client.post(
        f"/api/v1/projects/{project_id}/wbs/nodes", headers=headers, json=payload
    )
    assert created.status_code == 201, created.text
    return created.json()


def _quantity(client, headers, project_id, code, planned, wbs_id=None):
    payload = {"code": code, "name": f"量 {code}", "unit": "m", "planned_quantity": planned}
    if wbs_id:
        payload["wbs_node_id"] = wbs_id
    created = client.post(
        f"/api/v1/projects/{project_id}/quantities", headers=headers, json=payload
    )
    assert created.status_code == 201, created.text
    return created.json()


def _reviewer_headers(client, owner):
    email = f"qrev-{uuid.uuid4().hex[:10]}@example.com"
    owner2 = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Passw0rd123",
            "full_name": "Q Reviewer",
            "tenant_name": "R Co",
            "tenant_code": email.split("@")[0],
        },
    )
    assert owner2.status_code == 201, owner2.text
    invite = client.post(
        f"/api/v1/tenants/{owner['tenant_id']}/memberships",
        json={"email": email, "role_codes": ["tenant_admin"]},
        headers=owner["headers"],
    )
    assert invite.status_code == 201, invite.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _approved_quantity(client, headers, item, approved):
    approved_response = client.post(
        f"/api/v1/quantities/{item['id']}/approve",
        headers=headers,
        json={"approved_quantity": approved, "version": item["version"], "reason": "基线核准"},
    )
    assert approved_response.status_code == 200, approved_response.text
    return approved_response.json()


def test_concurrent_quantity_confirm_single_winner(client, tenant_a):
    """Two confirmations of one declaration: exactly one wins; no double counting."""
    headers = tenant_a["headers"]
    project = _project(client, headers, "RACE-CONFIRM")
    raw_item = _quantity(client, headers, project["id"], "Q1", "100")
    item = _approved_quantity(client, headers, raw_item, "100")
    declared = client.post(
        f"/api/v1/quantities/{item['id']}/progress",
        headers=headers,
        json={"quantity": "60"},
    )
    assert declared.status_code == 201, declared.text
    entry = declared.json()

    reviewer = _reviewer_headers(client, tenant_a)

    def confirm(r: int) -> int:
        response = client.post(
            f"/api/v1/quantity-progress/{entry['id']}/confirm",
            headers=reviewer,
            json={"version": r},
        )
        return response.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(confirm, [1, 1]))

    assert 200 in statuses, statuses
    assert 409 in statuses, statuses
    refreshed = client.get(f"/api/v1/quantities/{item['id']}", headers=headers)
    assert float(refreshed.json()["completed_quantity"]) == 60.0
    assert refreshed.json()["version"] >= 2, refreshed.json()


def test_concurrent_quantity_confirm_overrun_guard(client, tenant_a):
    """Two different declarations cannot both confirm past the approved baseline."""
    headers = tenant_a["headers"]
    project = _project(client, headers, "RACE-OVERRUN")
    raw_item = _quantity(client, headers, project["id"], "Q2", "100")
    item = _approved_quantity(client, headers, raw_item, "100")
    entry_ids = []
    for amount in ("70", "60"):
        declared = client.post(
            f"/api/v1/quantities/{item['id']}/progress",
            headers=headers,
            json={"quantity": amount},
        )
        assert declared.status_code == 201, declared.text
        entry_ids.append(declared.json()["id"])

    reviewer = _reviewer_headers(client, tenant_a)

    def confirm(entry_id: str) -> int:
        response = client.post(
            f"/api/v1/quantity-progress/{entry_id}/confirm",
            headers=reviewer,
            json={"version": 1},
        )
        return response.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(confirm, entry_ids))

    assert 200 in statuses, statuses
    assert 409 in statuses, statuses
    refreshed = client.get(f"/api/v1/quantities/{item['id']}", headers=headers)
    assert float(refreshed.json()["completed_quantity"]) <= 100.0


def test_concurrent_duplicate_wbs_child_single_winner(client, tenant_a):
    """A concurrent duplicate code under the same parent cannot both create."""
    headers = tenant_a["headers"]
    project = _project(client, headers, "RACE-WBS")
    root = _wbs(client, headers, project["id"], "10", "根节点")

    def create(name: str) -> int:
        response = client.post(
            f"/api/v1/projects/{project['id']}/wbs/nodes",
            headers=headers,
            json={
                "code": "10.1",
                "name": name,
                "parent_id": root["id"],
                "node_type": "work_package",
            },
        )
        return response.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(create, ["甲", "乙"]))

    assert statuses.count(201) == 1, statuses
    assert 409 in statuses, statuses
    tree = client.get(f"/api/v1/projects/{project['id']}/wbs/tree", headers=headers)
    children = tree.json()[0]["children"]
    assert len([child for child in children if child["code"] == "10.1"]) == 1


def test_cross_project_quantity_progress_task_binding_rejected(client, tenant_a, tenant_b):
    """A quantity declaration cannot reference a task from another project/tenant."""
    project_a = _project(client, tenant_a["headers"], "RACE-LINK")
    task_b = client.post(
        f"/api/v1/projects/{_project_id_of(client, tenant_b)}/tasks",
        headers=tenant_b["headers"],
        json={"code": "TB-1", "name": "其他项目任务"},
    )
    assert task_b.status_code == 201, task_b.text
    raw_item = _quantity(client, tenant_a["headers"], project_a["id"], "Q3", "10")
    item = _approved_quantity(client, tenant_a["headers"], raw_item, "10")
    declared = client.post(
        f"/api/v1/quantities/{item['id']}/progress",
        headers=tenant_a["headers"],
        json={
            "quantity": "5",
            "task_id": task_b.json()["id"],
        },
    )
    assert declared.status_code == 422, declared.text
    assert declared.json()["code"] == "task_project_mismatch"


def _project_id_of(client, tenant) -> str:
    listing = client.get("/api/v1/projects", headers=tenant["headers"])
    assert listing.status_code == 200, listing.text
    items = listing.json()
    items = items.get("items") if isinstance(items, dict) else items
    if not items:
        created = client.post(
            "/api/v1/projects",
            headers=tenant["headers"],
            json={"code": f"RP-{uuid.uuid4().hex[:6]}", "name": "参照项目", "status": "active"},
        )
        assert created.status_code == 201, created.text
        return created.json()["id"]
    return items[0]["id"]


def test_concurrent_wbs_move_single_winner(client, tenant_a):
    """Two moves of the same node: row lock + version make exactly one succeed."""
    headers = tenant_a["headers"]
    project = _project(client, headers, "RACE-WBS3")
    root = _wbs(client, headers, project["id"], "30", "根")
    left = _wbs(client, headers, project["id"], "30.1", "左", root["id"])
    right = _wbs(client, headers, project["id"], "30.2", "右", root["id"])
    target = _wbs(client, headers, project["id"], "30.3", "目标", left["id"])

    def move(to_parent: str) -> int:
        response = client.post(
            f"/api/v1/wbs/nodes/{right['id']}/move",
            headers=headers,
            json={"parent_id": to_parent, "version": 1, "reason": "并发移动"},
        )
        return response.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(move, [target["id"], left["id"]]))

    assert 200 in statuses, statuses
    assert any(code in (409, 422) for code in statuses), statuses
    refreshed = client.get(f"/api/v1/wbs/nodes/{right['id']}", headers=headers)
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["version"] >= 2, refreshed.json()
