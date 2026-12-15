"""v0.6.0 negative-path integrity: tenancy, permissions, state, idempotency.

The counterpart of ``test_v060_commissioning_loop``: every scenario here must
be *rejected by the server* (403/404/409/422) with the documented error code,
and the persisted state must remain untouched.
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration

INSPECTOR_PERMISSIONS = (
    "commissioning.read",
    "commissioning.execute",
    "acceptance.read",
    "acceptance.manage",
    "quality.issue.reinspect",
    "quality.issue.accept",
    "project.issue.read",
    "project.read",
)


def _user_with_permission(client, tenant_a, permission_codes, suffix):
    """Register a user, give them a tenant-scope custom role, return headers."""
    email = f"{suffix}-{uuid.uuid4().hex[:8]}@example.com"
    created = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Passw0rd123",
            "full_name": suffix,
            "tenant_name": "Neg Co",
        },
    )
    assert created.status_code == 201, created.text
    role_code = f"r-{uuid.uuid4().hex[:6]}"
    role = client.post(
        "/api/v1/roles",
        headers=tenant_a["headers"],
        json={
            "code": role_code,
            "name": suffix,
            "scope": "tenant",
            "permission_codes": list(permission_codes),
        },
    )
    assert role.status_code == 201, role.text
    invite = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": email, "role_codes": [role_code]},
    )
    assert invite.status_code in (200, 201), invite.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _minimal_project(client, headers, code):
    project = create_project(client, headers, code=code, name=code)
    pid = project["id"]
    system = client.post(
        f"/api/v1/projects/{pid}/systems",
        json={"code": f"SYS-{code}", "name": "监控系统"},
        headers=headers,
    )
    assert system.status_code == 201, system.text
    point = client.post(
        f"/api/v1/projects/{pid}/points",
        json={"code": f"PT-{code}", "name": "点位", "system_id": system.json()["id"]},
        headers=headers,
    )
    assert point.status_code == 201, point.text
    return pid, system.json(), point.json()


def _submittable_acceptance(client, headers, pid, system, point, code):
    """Drive the object to a state where acceptance submission is allowed."""
    task = _test_task(client, headers, pid, system, point, code)
    item_id = task["items"][0]["id"]
    done = client.post(
        f"/api/v1/commissioning/tasks/{task['id']}/execute",
        json={"items": [{"item_id": item_id, "result": "pass"}]},
        headers=headers,
    )
    assert done.status_code == 200, done.text
    for to_status in ("in_progress", "installed", "tested"):
        resp = client.post(
            f"/api/v1/points/{point['id']}/transitions",
            json={"to_status": to_status, "reason": "调试完成"},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
    acceptance = client.post(
        f"/api/v1/projects/{pid}/acceptances",
        json={
            "acceptance_code": f"AC-{code}",
            "name": "验收",
            "point_id": point["id"],
        },
        headers=headers,
    )
    assert acceptance.status_code == 201, acceptance.text
    return acceptance.json()


def _test_task(client, headers, pid, system, point, code="CT-N"):
    resp = client.post(
        f"/api/v1/projects/{pid}/commissioning/tasks",
        json={
            "task_code": f"{code}-{uuid.uuid4().hex[:4]}",
            "name": "调试任务",
            "system_id": system["id"],
            "point_id": point["id"],
            "items": [{"name": "通电自检", "required": True}],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# --- tenancy / project isolation --------------------------------------------


def test_cross_project_object_reference_is_rejected(client, tenant_a):
    headers = tenant_a["headers"]
    pid_a, system_a, _ = _minimal_project(client, headers, "NEG-A")
    _, _, point_b = _minimal_project(client, headers, "NEG-B")

    resp = client.post(
        f"/api/v1/projects/{pid_a}/commissioning/tasks",
        json={
            "task_code": "CT-XREF",
            "name": "跨项目引用",
            "system_id": system_a["id"],
            "point_id": point_b["id"],
        },
        headers=headers,
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "commissioning_object_mismatch"


def test_cross_tenant_object_reference_is_rejected(client, tenant_a, tenant_b):
    headers = tenant_a["headers"]
    pid_b, _, _ = _minimal_project(client, tenant_b["headers"], "NEG-TB")

    resp = client.post(
        f"/api/v1/projects/{pid_b}/commissioning/tasks",
        json={"task_code": "CT-XT", "name": "跨租户", "point_id": str(uuid.uuid4())},
        headers=headers,
    )
    assert resp.status_code == 404, resp.text

    # Tenant A also cannot list tenant B's commissioning tasks.
    resp = client.get(
        f"/api/v1/projects/{pid_b}/commissioning/tasks", headers=headers
    )
    assert resp.status_code == 404, resp.text


def test_foreign_task_is_invisible(client, tenant_a, tenant_b):
    headers = tenant_a["headers"]
    pid_b, system_b, point_b = _minimal_project(client, tenant_b["headers"], "NEG-TB2")
    task = _test_task(client, tenant_b["headers"], pid_b, system_b, point_b, "CTB")

    resp = client.get(
        f"/api/v1/commissioning/tasks/{task['id']}", headers=headers
    )
    assert resp.status_code == 404, resp.text
    resp = client.post(
        f"/api/v1/commissioning/tasks/{task['id']}/execute",
        json={"result": "pass"},
        headers=headers,
    )
    assert resp.status_code == 404, resp.text


# --- permission enforcement --------------------------------------------------


def test_member_without_execute_permission_is_denied(client, tenant_a):
    headers = tenant_a["headers"]
    member_headers = _user_with_permission(
        client, tenant_a, ("commissioning.read", "acceptance.read", "project.read"), "ro"
    )
    pid, system, point = _minimal_project(client, headers, "NEG-PERM")
    task = _test_task(client, headers, pid, system, point, "CTP")

    # reading is allowed for this role
    assert (
        client.get(
            f"/api/v1/commissioning/tasks/{task['id']}", headers=member_headers
        ).status_code
        == 200
    )
    # executing is not
    resp = client.post(
        f"/api/v1/commissioning/tasks/{task['id']}/execute",
        json={"result": "pass"},
        headers=member_headers,
    )
    assert resp.status_code == 403, resp.text
    assert resp.json()["code"] == "permission_denied"

    # creating an acceptance is denied as well
    resp = client.post(
        f"/api/v1/projects/{pid}/acceptances",
        json={"acceptance_code": "AC-NOPERM", "name": "x", "point_id": point["id"]},
        headers=member_headers,
    )
    assert resp.status_code == 403, resp.text


def test_sign_off_is_denied_without_manage_permission(client, tenant_a):
    headers = tenant_a["headers"]
    executor = _user_with_permission(
        client,
        tenant_a,
        INSPECTOR_PERMISSIONS + ("acceptance.manage",),
        "signer-candidate",
    )
    pid, system, point = _minimal_project(client, headers, "NEG-SIGN")
    acceptance = client.post(
        f"/api/v1/projects/{pid}/acceptances",
        json={"acceptance_code": "AC-SIGN", "name": "验收", "point_id": point["id"]},
        headers=headers,
    )
    assert acceptance.status_code == 201, acceptance.text

    # a user with only commissioning.execute cannot decide an acceptance
    doer = _user_with_permission(
        client,
        tenant_a,
        ("commissioning.read", "commissioning.execute", "acceptance.read", "project.read"),
        "doer",
    )
    resp = client.post(
        f"/api/v1/acceptances/{acceptance.json()['id']}/submit",
        headers=doer,
    )
    assert resp.status_code == 403, resp.text
    assert resp.json()["code"] == "permission_denied"
    assert executor  # roles were provisioned for the future RC, kept explicit


# --- state machine -----------------------------------------------------------


def test_illegal_transitions_are_rejected(client, tenant_a):
    headers = tenant_a["headers"]
    pid, system, point = _minimal_project(client, headers, "NEG-ST")
    task = _test_task(client, headers, pid, system, point, "CTS")

    # cancel from planned is legal; executing afterwards is not
    cancelled = client.post(
        f"/api/v1/commissioning/tasks/{task['id']}/cancel",
        json={"reason": "取消"},
        headers=headers,
    )
    assert cancelled.status_code == 200, cancelled.text

    resp = client.post(
        f"/api/v1/commissioning/tasks/{task['id']}/execute",
        json={"result": "pass"},
        headers=headers,
    )
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "commissioning_invalid_transition"

    # retest of a cancelled task is illegal too
    resp = client.post(
        f"/api/v1/commissioning/tasks/{task['id']}/retest",
        json={"task_code": "CT-RT", "reason": "取消后复测"},
        headers=headers,
    )
    assert resp.status_code == 409, resp.text

    # required item missing → server refuses to invent a result
    pid2, system2, point2 = _minimal_project(client, headers, "NEG-ST2")
    task2 = _test_task(client, headers, pid2, system2, point2, "CTS2")
    resp = client.post(
        f"/api/v1/commissioning/tasks/{task2['id']}/execute",
        json={"items": [], "result": "pass"},
        headers=headers,
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "commissioning_required_item_missing"


def test_foreign_or_duplicate_check_items_are_rejected(client, tenant_a):
    headers = tenant_a["headers"]
    pid, system, point = _minimal_project(client, headers, "NEG-ITEM")
    task = _test_task(client, headers, pid, system, point, "CTI")
    item_id = task["items"][0]["id"]
    other_task = _test_task(client, headers, pid, system, point, "CTI2")
    foreign_item = other_task["items"][0]["id"]

    resp = client.post(
        f"/api/v1/commissioning/tasks/{task['id']}/execute",
        json={"items": [{"item_id": foreign_item, "result": "pass"}], "result": "pass"},
        headers=headers,
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "commissioning_item_mismatch"

    resp = client.post(
        f"/api/v1/commissioning/tasks/{task['id']}/execute",
        json={
            "items": [
                {"item_id": item_id, "result": "pass"},
                {"item_id": item_id, "result": "pass"},
            ],
        },
        headers=headers,
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "commissioning_duplicate_item"

    # a failure with a required item missing cannot pass either
    resp = client.post(
        f"/api/v1/commissioning/tasks/{task['id']}/execute",
        json={"items": [], "result": "blocked"},
        headers=headers,
    )
    assert resp.status_code == 422, resp.text


# --- idempotency / history protection ---------------------------------------


def test_decided_task_cannot_be_overwritten(client, tenant_a):
    headers = tenant_a["headers"]
    pid, system, point = _minimal_project(client, headers, "NEG-IDEM")
    task = _test_task(client, headers, pid, system, point, "CTID")
    item_id = task["items"][0]["id"]

    first = client.post(
        f"/api/v1/commissioning/tasks/{task['id']}/execute",
        json={"items": [{"item_id": item_id, "result": "pass"}]},
        headers=headers,
    )
    assert first.status_code == 200, first.text

    for payload in (
        {
            "items": [{"item_id": item_id, "result": "fail"}],
            "issue": {"issue_code": "QI-OVER", "issue_title": "覆盖尝试"},
        },
        {"result": "blocked"},
    ):
        resp = client.post(
            f"/api/v1/commissioning/tasks/{task['id']}/execute",
            json=payload,
            headers=headers,
        )
        assert resp.status_code == 409, resp.text

    history = client.get(
        f"/api/v1/commissioning/tasks/{task['id']}/history", headers=headers
    ).json()
    assert [row["to_status"] for row in history] == ["planned", "passed"]
    current = client.get(
        f"/api/v1/commissioning/tasks/{task['id']}", headers=headers
    ).json()
    assert current["result"] == "pass"


def test_accepted_acceptance_is_locked(client, tenant_a):
    headers = tenant_a["headers"]
    inspector = _user_with_permission(
        client, tenant_a, INSPECTOR_PERMISSIONS, "acc-inspector"
    )
    pid, system, point = _minimal_project(client, headers, "NEG-ACC")
    acceptance = _submittable_acceptance(client, headers, pid, system, point, "LOCK")

    resp = client.post(
        f"/api/v1/acceptances/{acceptance['id']}/submit", headers=headers
    )
    assert resp.status_code == 200, resp.text
    resp = client.post(
        f"/api/v1/acceptances/{acceptance['id']}/decide",
        json={"decision": "accepted", "conclusion": "ok", "version": 2},
        headers=inspector,
    )
    assert resp.status_code == 200, resp.text

    # no further submit/decide/patch on a decided acceptance
    resp = client.post(
        f"/api/v1/acceptances/{acceptance['id']}/submit", headers=headers
    )
    assert resp.status_code == 409, resp.text
    resp = client.post(
        f"/api/v1/acceptances/{acceptance['id']}/decide",
        json={"decision": "rejected", "reject_reason": "x", "version": 3},
        headers=inspector,
    )
    assert resp.status_code == 409, resp.text
    resp = client.patch(
        f"/api/v1/acceptances/{acceptance['id']}",
        json={"name": "改名", "version": 3},
        headers=headers,
    )
    assert resp.status_code == 409, resp.text


def test_acceptance_version_conflict_is_reported(client, tenant_a):
    headers = tenant_a["headers"]
    inspector = _user_with_permission(
        client, tenant_a, INSPECTOR_PERMISSIONS, "acc-ver"
    )
    pid, system, point = _minimal_project(client, headers, "NEG-VER")
    acceptance = _submittable_acceptance(client, headers, pid, system, point, "VER")
    assert (
        client.post(
            f"/api/v1/acceptances/{acceptance['id']}/submit", headers=headers
        ).status_code
        == 200
    )
    resp = client.post(
        f"/api/v1/acceptances/{acceptance['id']}/decide",
        json={"decision": "accepted", "conclusion": "ok", "version": 1},
        headers=inspector,
    )
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "acceptance_version_conflict"


# --- transactional atomicity -------------------------------------------------


def test_failed_issue_link_rolls_back_the_whole_execution(client, tenant_a):
    """A duplicate issue code must roll back task status AND history."""
    headers = tenant_a["headers"]
    pid, system, point = _minimal_project(client, headers, "NEG-TX")
    task = _test_task(client, headers, pid, system, point, "CTX")
    item_id = task["items"][0]["id"]

    # create the issue code first so the in-transaction insert collides
    first = client.post(
        f"/api/v1/commissioning/tasks/{task['id']}/execute",
        json={"items": [{"item_id": item_id, "result": "pass"}]},
        headers=headers,
    )
    assert first.status_code == 200, first.text

    # a second task whose failure reuses the same issue code must fail wholly
    task2 = _test_task(client, headers, pid, system, point, "CTX2")
    item2 = task2["items"][0]["id"]
    collision = client.post(
        f"/api/v1/commissioning/tasks/{task2['id']}/execute",
        json={
            "items": [{"item_id": item2, "result": "fail"}],
            "issue": {"issue_code": "DUP-CODE", "issue_title": "first"},
        },
        headers=headers,
    )
    assert collision.status_code == 200, collision.text

    task3 = _test_task(client, headers, pid, system, point, "CTX3")
    item3 = task3["items"][0]["id"]
    dup = client.post(
        f"/api/v1/commissioning/tasks/{task3['id']}/execute",
        json={
            "items": [{"item_id": item3, "result": "fail"}],
            "issue": {"issue_code": "DUP-CODE", "issue_title": "second"},
        },
        headers=headers,
    )
    assert dup.status_code == 409, dup.text

    # task3 is untouched: still planned, no history row
    current = client.get(
        f"/api/v1/commissioning/tasks/{task3['id']}", headers=headers
    ).json()
    assert current["status"] == "planned"
    assert current["result"] is None
    history = client.get(
        f"/api/v1/commissioning/tasks/{task3['id']}/history", headers=headers
    ).json()
    # only the creation entry exists — the failed execution wrote nothing
    assert [row["to_status"] for row in history] == ["planned"]


# --- concurrency -------------------------------------------------------------


def test_concurrent_acceptance_decisions_have_one_winner(client, tenant_a):
    headers = tenant_a["headers"]
    inspector = _user_with_permission(
        client, tenant_a, INSPECTOR_PERMISSIONS, "acc-race"
    )
    pid, system, point = _minimal_project(client, headers, "NEG-RACE")
    acceptance = _submittable_acceptance(client, headers, pid, system, point, "RACE")
    assert (
        client.post(
            f"/api/v1/acceptances/{acceptance['id']}/submit", headers=headers
        ).status_code
        == 200
    )

    def decide(_i):
        return client.post(
            f"/api/v1/acceptances/{acceptance['id']}/decide",
            json={"decision": "accepted", "conclusion": "并发", "version": 2},
            headers=inspector,
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(decide, range(4)))

    codes = sorted(r.status_code for r in responses)
    assert codes == [200, 409, 409, 409], codes
    winners = [r for r in responses if r.status_code == 200]
    assert winners[0].json()["status"] == "accepted"

    final = client.get(
        f"/api/v1/acceptances/{acceptance['id']}", headers=inspector
    ).json()
    assert final["status"] == "accepted"
    assert final["version"] == 3
