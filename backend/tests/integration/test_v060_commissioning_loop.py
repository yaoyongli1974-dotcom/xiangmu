"""v0.6.0 professional delivery loop (real API + real PostgreSQL).

Covers the task-book success criterion end to end:

  engineering system → device + point → binding → WBS/task → construction
  record → quantity baseline → commissioning test → failure + registered issue →
  rectification → reinspection → closed issue → retest → passed → acceptance
  submitted and signed off by a second person → traceability queries.

Every assertion below reads back persisted state; nothing is mocked.
"""

from __future__ import annotations

import uuid

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


#: Permissions of the person who fixes the defect (no reinspection rights).
RECTIFIER_PERMISSIONS = (
    "project.read",
    "project.issue.read",
    "quality.issue.assign",
    "quality.issue.rectify",
    # Reinspection right WITHOUT the acceptance right: this is exactly the
    # combination where the separation-of-duties rule must reject a self check.
    "quality.issue.reinspect",
)

#: Permissions the second human needs to run and sign off the loop.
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


def _second_human(
    client, tenant_a, permission_codes=INSPECTOR_PERMISSIONS
) -> tuple[dict, str]:
    """Invite a second user into tenant A with a tenant-scope inspector role.

    The builtin ``quality_inspector`` role is project-scoped and, in the
    current permission resolution, project-scoped grants are not part of the
    principal that ``tenant_access`` checks (see the v0.6.0 gap report). The
    test therefore uses the supported path: a custom *tenant*-scope role with
    the same permission codes, assigned at invite time.
    """
    email = f"human-{uuid.uuid4().hex[:8]}@example.com"
    created = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Passw0rd123",
            "full_name": "Second Human",
            "tenant_name": "Second Co",
        },
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["user_id"]

    role_code = f"inspector-{uuid.uuid4().hex[:6]}"
    role = client.post(
        "/api/v1/roles",
        headers=tenant_a["headers"],
        json={
            "code": role_code,
            "name": "Loop Inspector",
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
    return (
        {"Authorization": f"Bearer {login.json()['access_token']}"},
        user_id,
    )


def _setup_project_objects(client, headers, pid):
    """System, installed device, point, binding, WBS, task, record, quantity."""
    system = client.post(
        f"/api/v1/projects/{pid}/systems",
        json={"code": "SYS-CCTV", "name": "视频监控系统"},
        headers=headers,
    )
    assert system.status_code == 201, system.text
    system = system.json()

    device = client.post(
        f"/api/v1/projects/{pid}/equipment",
        json={
            "code": "EQ-CAM-01",
            "name": "枪式摄像机",
            "system_id": system["id"],
            "category": "equipment",
            "quantity": "1",
            "unit": "set",
        },
        headers=headers,
    )
    assert device.status_code == 201, device.text
    device = device.json()
    installed = client.post(
        f"/api/v1/equipment/{device['id']}/transitions",
        json={"to_status": "installed", "reason": "mounted on wall"},
        headers=headers,
    )
    assert installed.status_code == 200, installed.text

    point = client.post(
        f"/api/v1/projects/{pid}/points",
        json={
            "code": "PT-1F-001",
            "name": "一层东门摄像机点位",
            "system_id": system["id"],
            "floor": "1F",
            "room": "东门",
        },
        headers=headers,
    )
    assert point.status_code == 201, point.text
    point = point.json()

    binding = client.post(
        f"/api/v1/equipment/{device['id']}/bindings",
        json={
            "equipment_id": device["id"],
            "point_id": point["id"],
            "quantity": "1",
        },
        headers=headers,
    )
    assert binding.status_code == 201, binding.text

    wbs = client.post(
        f"/api/v1/projects/{pid}/wbs/nodes",
        json={"code": "W-1F", "name": "一层施工", "node_type": "floor"},
        headers=headers,
    )
    assert wbs.status_code == 201, wbs.text

    task = client.post(
        f"/api/v1/projects/{pid}/tasks",
        json={
            "code": "T-INSTALL-01",
            "name": "摄像机安装",
            "task_type": "install",
            "system_id": system["id"],
            "point_id": point["id"],
            "wbs_node_id": wbs.json()["id"],
        },
        headers=headers,
    )
    assert task.status_code == 201, task.text

    record = client.post(
        f"/api/v1/projects/{pid}/construction-records",
        json={
            "record_code": "CR-001",
            "record_date": "2026-12-16",
            "content": "一层东门摄像机立杆安装完成",
            "record_type": "install",
            "point_id": point["id"],
            "equipment_id": device["id"],
            "task_id": task.json()["id"],
            "work_quantity": "1",
            "quantity_unit": "set",
        },
        headers=headers,
    )
    assert record.status_code == 201, record.text

    quantity = client.post(
        f"/api/v1/projects/{pid}/quantities",
        json={"code": "Q-CAM", "name": "摄像机安装", "unit": "set", "planned_quantity": "10"},
        headers=headers,
    )
    assert quantity.status_code == 201, quantity.text
    approved = client.post(
        f"/api/v1/quantities/{quantity.json()['id']}/approve",
        json={"approved_quantity": "10", "reason": "baseline", "version": 1},
        headers=headers,
    )
    assert approved.status_code == 200, approved.text

    return {
        "system": system,
        "device": device,
        "point": point,
        "task": task.json(),
        "record": record.json(),
        "quantity": approved.json(),
    }


def _create_test_task(client, headers, pid, obj):
    resp = client.post(
        f"/api/v1/projects/{pid}/commissioning/tasks",
        json={
            "task_code": "CT-001",
            "name": "一层东门摄像机调试",
            "system_id": obj["system"]["id"],
            "point_id": obj["point"]["id"],
            "items": [
                {"name": "通电自检", "required": True},
                {"name": "图像清晰度", "required": True},
                {"name": "夜间红外效果", "required": False},
            ],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_full_professional_loop(client, tenant_a):
    headers = tenant_a["headers"]
    inspector_headers, inspector_id = _second_human(client, tenant_a)
    rectifier_headers, rectifier_id = _second_human(
        client, tenant_a, RECTIFIER_PERMISSIONS
    )
    project = create_project(client, headers, code="LOOP-01", name="弱电智能化项目")
    pid = project["id"]
    obj = _setup_project_objects(client, headers, pid)

    # --- commissioning: first execution fails and registers an issue --------
    test_task = _create_test_task(client, headers, pid, obj)
    assert test_task["status"] == "planned"
    assert len(test_task["items"]) == 3

    item_ids = {item["name"]: item["id"] for item in test_task["items"]}
    failed = client.post(
        f"/api/v1/commissioning/tasks/{test_task['id']}/execute",
        json={
            "items": [
                {"item_id": item_ids["通电自检"], "result": "pass"},
                {"item_id": item_ids["图像清晰度"], "result": "fail", "note": "偏暗"},
                {"item_id": item_ids["夜间红外效果"], "result": "not_applicable"},
            ],
            "result_note": "图像偏暗，需调整光圈",
            "issue": {
                "issue_code": "QI-001",
                "issue_title": "摄像机图像偏暗",
                "severity": "medium",
                "rectification_deadline": "2026-12-20",
            },
        },
        headers=headers,
    )
    assert failed.status_code == 200, failed.text
    failed = failed.json()
    assert failed["status"] == "failed"
    assert failed["result"] == "fail"
    assert failed["issue_id"] is not None

    # Re-execution of a decided task is rejected (idempotency / no overwrite).
    repeat = client.post(
        f"/api/v1/commissioning/tasks/{test_task['id']}/execute",
        json={"result": "pass"},
        headers=headers,
    )
    assert repeat.status_code == 409
    assert repeat.json()["code"] == "commissioning_invalid_transition"

    history = client.get(
        f"/api/v1/commissioning/tasks/{test_task['id']}/history", headers=headers
    )
    assert history.status_code == 200
    assert [row["to_status"] for row in history.json()] == ["planned", "failed"]

    # --- rectification loop on the registered issue -------------------------
    issue_id = failed["issue_id"]
    assigned = client.post(
        f"/api/v1/issues/{issue_id}/assign",
        json={"assignee_user_id": rectifier_id, "reason": "own the fix"},
        headers=headers,
    )
    assert assigned.status_code == 200, assigned.text
    started = client.post(
        f"/api/v1/issues/{issue_id}/rectify/start", headers=rectifier_headers
    )
    assert started.status_code == 200, started.text
    submitted = client.post(
        f"/api/v1/issues/{issue_id}/rectifications",
        json={"description": "调整光圈并重新标定", "evidence_note": "现场照片"},
        headers=rectifier_headers,
    )
    assert submitted.status_code == 201, submitted.text

    # The rectifier cannot reinspect their own rectification: they hold no
    # acceptance right, so the separation-of-duties rule applies.
    self_reinspect = client.post(
        f"/api/v1/issues/{issue_id}/reinspections",
        json={"result": "passed"},
        headers=rectifier_headers,
    )
    assert self_reinspect.status_code == 422
    assert self_reinspect.json()["code"] == "reinspection_self_forbidden"

    reinspect = client.post(
        f"/api/v1/issues/{issue_id}/reinspections",
        json={"result": "passed", "opinion": "复测正常"},
        headers=inspector_headers,
    )
    assert reinspect.status_code == 201, reinspect.text
    closed = client.post(
        f"/api/v1/issues/{issue_id}/accept",
        json={"acceptance_result": "整改验收通过", "reason": "retest ok"},
        headers=inspector_headers,
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "closed"

    # --- retest: the failed row keeps its result ----------------------------
    retest = client.post(
        f"/api/v1/commissioning/tasks/{test_task['id']}/retest",
        json={"task_code": "CT-001-R", "reason": "整改后复测"},
        headers=headers,
    )
    assert retest.status_code == 201, retest.text
    retest = retest.json()
    assert retest["status"] == "planned"
    assert retest["issue_id"] == issue_id

    original = client.get(
        f"/api/v1/commissioning/tasks/{test_task['id']}", headers=headers
    ).json()
    assert original["status"] == "failed"
    assert original["result"] == "fail"

    retest_items = {item["name"]: item["id"] for item in retest["items"]}
    passed = client.post(
        f"/api/v1/commissioning/tasks/{retest['id']}/execute",
        json={
            "items": [
                {"item_id": retest_items["通电自检"], "result": "pass"},
                {"item_id": retest_items["图像清晰度"], "result": "pass"},
                {"item_id": retest_items["夜间红外效果"], "result": "pass"},
            ],
            "result_note": "复测通过",
        },
        headers=headers,
    )
    assert passed.status_code == 200, passed.text
    assert passed.json()["status"] == "passed"
    assert passed.json()["result"] == "pass"

    # --- move the point to tested, then accept -----------------------------
    for to_status in ("installed", "tested"):
        resp = client.post(
            f"/api/v1/points/{obj['point']['id']}/transitions",
            json={"to_status": to_status, "reason": "commissioned"},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text

    acceptance = client.post(
        f"/api/v1/projects/{pid}/acceptances",
        json={
            "acceptance_code": "AC-001",
            "name": "一层东门摄像机点位验收",
            "point_id": obj["point"]["id"],
            "scope_note": "点位及绑定设备",
            "acceptance_date": "2026-12-16",
        },
        headers=headers,
    )
    assert acceptance.status_code == 201, acceptance.text
    acceptance = acceptance.json()
    assert acceptance["status"] == "draft"

    # The submitter may not sign their own acceptance.
    submitted_acc = client.post(
        f"/api/v1/acceptances/{acceptance['id']}/submit", headers=headers
    )
    assert submitted_acc.status_code == 200, submitted_acc.text
    self_decide = client.post(
        f"/api/v1/acceptances/{acceptance['id']}/decide",
        json={"decision": "accepted", "conclusion": "合格", "version": 2},
        headers=headers,
    )
    assert self_decide.status_code == 422
    assert self_decide.json()["code"] == "acceptance_self_review_forbidden"

    decided = client.post(
        f"/api/v1/acceptances/{acceptance['id']}/decide",
        json={"decision": "accepted", "conclusion": "点位验收合格", "version": 2},
        headers=inspector_headers,
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "accepted"

    # Deciding twice is rejected.
    again = client.post(
        f"/api/v1/acceptances/{acceptance['id']}/decide",
        json={"decision": "rejected", "reject_reason": "x", "version": 3},
        headers=inspector_headers,
    )
    assert again.status_code == 409

    # --- independent fulfilment metrics ------------------------------------
    compliance = client.get(f"/api/v1/projects/{pid}/compliance", headers=headers)
    assert compliance.status_code == 200, compliance.text
    body = compliance.json()
    assert body["points_total"] == 1
    assert body["points_tested"] == 1
    assert body["devices_total"] == 1
    assert body["devices_tested"] == 1
    assert body["construction_records_total"] == 1
    assert body["construction_records_confirmed"] == 0
    assert body["tasks_total"] == 1
    assert body["commissioning_tasks_total"] == 2
    assert body["commissioning_tasks_passed"] == 1
    assert body["commissioning_tasks_failed"] == 1
    assert body["commissioning_tasks_open"] == 0
    assert body["issues_total"] == 1
    assert body["issues_closed"] == 1
    assert body["acceptances_total"] == 1
    assert body["acceptances_passed"] == 1
    # Ratios are independent: 0/1 task, 1/2 tests, 1/1 issue, 1/1 acceptance.
    assert body["task_completion_rate"] == 0.0
    assert body["commissioning_test_pass_rate"] == 0.5
    assert body["issue_closure_rate"] == 1.0
    assert body["acceptance_pass_rate"] == 1.0

    systems = {row["system_code"]: row for row in body["systems"]}
    assert "SYS-CCTV" in systems
    assert systems["SYS-CCTV"]["tests_total"] == 2
    assert systems["SYS-CCTV"]["tests_passed"] == 1
    assert systems["SYS-CCTV"]["tests_failed"] == 1
    assert systems["SYS-CCTV"]["issues_open"] == 0

    # --- traceability -------------------------------------------------------
    issue_history = client.get(f"/api/v1/issues/{issue_id}/history", headers=headers)
    assert issue_history.status_code == 200
    assert [row["to_status"] for row in issue_history.json()] == [
        "open",
        "assigned",
        "rectifying",
        "submitted_for_reinspection",
        "accepted",
        "closed",
    ]
    rectifications = client.get(
        f"/api/v1/issues/{issue_id}/rectifications", headers=headers
    )
    assert rectifications.status_code == 200
    assert len(rectifications.json()) == 1
    reinspections = client.get(
        f"/api/v1/issues/{issue_id}/reinspections", headers=headers
    )
    assert reinspections.status_code == 200
    assert reinspections.json()[0]["result"] == "passed"

    audit = client.get(
        "/api/v1/audit",
        params={"resource_type": "commissioning_task"},
        headers=headers,
    )
    assert audit.status_code == 200
    actions = {row["action"] for row in audit.json()["items"]}
    assert {"commissioning.task.create", "commissioning.task.execute"} <= actions


def test_acceptance_blocks_while_preconditions_unmet(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="LOOP-02", name="验收前置")
    pid = project["id"]
    obj = _setup_project_objects(client, headers, pid)
    # A planned (unfinished) test already blocks acceptance.
    _create_test_task(client, headers, pid, obj)

    # The point is still "open" and no test has run: submission must fail.
    acceptance = client.post(
        f"/api/v1/projects/{pid}/acceptances",
        json={
            "acceptance_code": "AC-PRE",
            "name": "未就绪验收",
            "point_id": obj["point"]["id"],
        },
        headers=headers,
    )
    assert acceptance.status_code == 201, acceptance.text
    submit = client.post(
        f"/api/v1/acceptances/{acceptance.json()['id']}/submit", headers=headers
    )
    assert submit.status_code == 422, submit.text
    codes = {f["code"] for f in submit.json()["details"]["failures"]}
    assert "point_not_tested" in codes
    assert "tests_not_passed" in codes

    # A system acceptance sees the same untested scope.
    sys_acceptance = client.post(
        f"/api/v1/projects/{pid}/acceptances",
        json={
            "acceptance_code": "AC-PRE-2",
            "name": "系统验收",
            "system_id": obj["system"]["id"],
        },
        headers=headers,
    )
    assert sys_acceptance.status_code == 201, sys_acceptance.text
    sys_submit = client.post(
        f"/api/v1/acceptances/{sys_acceptance.json()['id']}/submit", headers=headers
    )
    assert sys_submit.status_code == 422
    sys_codes = {f["code"] for f in sys_submit.json()["details"]["failures"]}
    assert "points_not_tested" in sys_codes
    assert "tests_not_passed" in sys_codes
