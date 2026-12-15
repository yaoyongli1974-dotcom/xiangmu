"""v0.4.1 repro tests: state-machine bypass, permission boundary, integrity drift.

Each test in this file reproduces one finding from the v0.4.1 review matrix
(docs/releases/v0.4.1/REVIEW_FINDINGS.md) BEFORE the fix is applied. A test that
fails on the unfixed codebase proves the finding is a TRUE_POSITIVE; the fix
must turn it green without weakening any other assertion.
"""

from __future__ import annotations

import threading
import uuid

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


def _task(client, headers, project_id, code="T-001", **kwargs):
    resp = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        json={"code": code, "name": "Cable tray", **kwargs},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _dep(client, headers, project_id, blocker_id, blocked_id):
    """Create `blocked_id` with a dependency on `blocker_id` (blocker must exist)."""
    resp = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        json={
            "code": f"T-{uuid.uuid4().hex[:6].upper()}",
            "name": "Blocked task",
            "dependencies": [blocker_id],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _member_without_review(client, tenant):
    """Invite a user holding project.task.manage but NOT construction.task.review
    into the tenant and return headers. The tenant owner holds every permission,
    so evidence-waiver paths need this restricted account to prove the
    completion gate actually fires."""
    email = f"worker-{uuid.uuid4().hex[:10]}@example.com"
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Passw0rd123",
            "full_name": "Site Worker",
            "tenant_name": "Worker Co",
            "tenant_code": email.split("@")[0],
        },
    )
    assert registered.status_code in (200, 201), registered.text
    role = client.post(
        "/api/v1/roles",
        headers=tenant["headers"],
        json={
            "code": f"executor-{uuid.uuid4().hex[:6]}",
            "name": "Executor",
            "scope": "tenant",
            "permission_codes": [
                "project.read",
                "project.task.read",
                "project.task.manage",
                "construction.record.read",
                "construction.record.manage",
            ],
        },
    )
    assert role.status_code == 201, role.text
    invite = client.post(
        f"/api/v1/tenants/{tenant['tenant_id']}/memberships",
        headers=tenant["headers"],
        json={"email": email, "role_codes": [role.json()["code"]]},
    )
    assert invite.status_code == 201, invite.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _confirmed_record(client, headers, project_id, task_id, code="R-001"):
    rec = client.post(
        f"/api/v1/projects/{project_id}/construction-records",
        headers=headers,
        json={
            "record_code": code,
            "record_date": "2026-12-01",
            "content": "done",
            "task_id": task_id,
            "progress": 100,
        },
    )
    assert rec.status_code == 201, rec.text
    submitted = client.post(f"/api/v1/construction-records/{rec.json()['id']}/submit",
        headers=headers)
    assert submitted.status_code == 200, submitted.text
    confirmed = client.post(f"/api/v1/construction-records/{rec.json()['id']}/confirm",
        headers=headers)
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


# ---------------------------------------------------------------------------
# P1-01: progress=100 PATCH auto-completes without dependency/evidence checks.
# ---------------------------------------------------------------------------

def test_p1_01_progress_patch_cannot_complete_without_evidence(client, tenant_a):
    headers = tenant_a["headers"]
    worker = _member_without_review(client, tenant_a)
    project = create_project(client, headers, code="V41-P1A")
    task = _task(client, headers, project["id"])
    assert task["status"] == "todo"

    # Move to in_progress via the legal transition endpoint.
    started = client.post(
        f"/api/v1/tasks/{task['id']}/transition",
        headers=headers,
        json={"to_status": "in_progress"},
    )
    assert started.status_code == 200, started.text

    # PATCH progress=100 with NO confirmed construction record and NO evidence
    # waiver permission: the generic PATCH path applies the SAME completion
    # rules as the state machine and must reject completion.
    patched = client.patch(
        f"/api/v1/tasks/{task['id']}",
        headers=worker,
        json={"progress": 100, "version": started.json()["version"]},
    )
    assert patched.status_code == 422, patched.text
    assert patched.json()["code"] == "task_completion_evidence_required"
    refreshed = client.get(f"/api/v1/tasks/{task['id']}", headers=headers)
    assert refreshed.json()["status"] == "in_progress"

    # With confirmed evidence in place, the same PATCH completes under the rules.
    _confirmed_record(client, headers, project["id"], task["id"], code="R-P1A")
    patched2 = client.patch(
        f"/api/v1/tasks/{task['id']}",
        headers=worker,
        json={"progress": 100, "version": started.json()["version"]},
    )
    assert patched2.status_code == 200, patched2.text
    assert patched2.json()["status"] == "completed"


def test_p1_01_progress_patch_cannot_complete_with_open_dependencies(client, tenant_a):
    headers = tenant_a["headers"]
    worker = _member_without_review(client, tenant_a)
    project = create_project(client, headers, code="V41-P1B")
    blocker = _task(client, headers, project["id"], code="T-BLOCK")
    blocked = _dep(client, headers, project["id"], blocker["id"], None)
    blocked_id = blocked["id"]

    started = client.post(
        f"/api/v1/tasks/{blocked_id}/transition",
        headers=headers,
        json={"to_status": "in_progress"},
    )
    assert started.status_code == 200, started.text

    _confirmed_record(client, headers, project["id"], blocked_id, code="R-P1B")

    patched = client.patch(
        f"/api/v1/tasks/{blocked_id}",
        headers=worker,
        json={"progress": 100, "version": started.json()["version"]},
    )
    # Even with evidence, unfinished dependencies block completion on PATCH —
    # same rule as transition_task.
    assert patched.status_code == 422, patched.text
    refreshed = client.get(f"/api/v1/tasks/{blocked_id}", headers=headers)
    assert refreshed.json()["status"] == "in_progress"


# ---------------------------------------------------------------------------
# P1-02: quality issues must not be closable via the legacy transition endpoint.
# ---------------------------------------------------------------------------

def test_p1_02_quality_issue_cannot_close_via_generic_transition(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="V41-P2A")
    issue = client.post(
        f"/api/v1/projects/{project['id']}/issues",
        headers=headers,
        json={"code": "IS-001", "title": "Grounding missing", "kind": "issue"},
    )
    assert issue.status_code == 201, issue.text
    iid = issue.json()["id"]

    # Direct open -> closed via the generic endpoint must be rejected for
    # quality issues (kind='issue'): rectification/reinspection required.
    closed = client.post(
        f"/api/v1/issues/{iid}/transition",
        headers=headers,
        json={"to_status": "closed"},
    )
    assert closed.status_code == 422, (
        f"P1-02 reproduced: generic transition closed a quality issue: {closed.text}"
    )

    # Direct open -> resolved likewise.
    resolved = client.post(
        f"/api/v1/issues/{iid}/transition",
        headers=headers,
        json={"to_status": "resolved"},
    )
    assert resolved.status_code == 422, resolved.text


def test_p1_02_risk_issue_legacy_transitions_still_work(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="V41-P2B")
    issue = client.post(
        f"/api/v1/projects/{project['id']}/issues",
        headers=headers,
        json={"code": "RK-001", "title": "Cable theft risk", "kind": "risk"},
    )
    assert issue.status_code == 201, issue.text
    iid = issue.json()["id"]

    step1 = client.post(
        f"/api/v1/issues/{iid}/transition", headers=headers, json={"to_status": "in_progress"}
    )
    assert step1.status_code == 200, step1.text
    step2 = client.post(
        f"/api/v1/issues/{iid}/transition", headers=headers, json={"to_status": "resolved"}
    )
    assert step2.status_code == 200, step2.text
    step3 = client.post(
        f"/api/v1/issues/{iid}/transition", headers=headers, json={"to_status": "closed"}
    )
    assert step3.status_code == 200, step3.text


# ---------------------------------------------------------------------------
# P1-03: assignee/reviewer must belong to the current tenant.
# ---------------------------------------------------------------------------

def test_p1_03_assignee_must_be_tenant_member(client, tenant_a, tenant_b):
    headers_a = tenant_a["headers"]
    project = create_project(client, headers_a, code="V41-P3A")

    # Bob belongs to tenant B only; Alice (tenant A) must not be able to
    # assign him as task assignee/reviewer.
    resp = client.post(
        f"/api/v1/projects/{project['id']}/tasks",
        headers=headers_a,
        json={
            "code": "T-X1",
            "name": "Cross-tenant assign",
            "assignee_user_id": tenant_b["user_id"],
        },
    )
    assert resp.status_code == 422, (
        f"P1-03 reproduced: cross-tenant assignee accepted: {resp.text}"
    )

    resp = client.post(
        f"/api/v1/projects/{project['id']}/tasks",
        headers=headers_a,
        json={
            "code": "T-X2",
            "name": "Cross-tenant reviewer",
            "reviewer_user_id": tenant_b["user_id"],
        },
    )
    assert resp.status_code == 422, resp.text


# ---------------------------------------------------------------------------
# P1-05: equipment-point bindings must be protected by project-composite FKs.
# ---------------------------------------------------------------------------

def test_p1_05_binding_rejects_cross_project_point_sql(admin_session_factory, tenant_a, tenant_b):
    """Direct-SQL cross-project binding insert must be rejected by the database.

    v0.4.1 adds ``project_id`` + project-composite FKs to
    ``equipment_point_bindings``. The test inserts equipment in project A and a
    point in project B (same tenant), then proves the database itself refuses
    the binding even when the service layer is bypassed.
    """
    from helpers import set_tenant_context
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    tenant_id = uuid.UUID(tenant_a["tenant_id"])
    with admin_session_factory() as admin:
        for code in ("V41-P5", "V41-P5B"):
            admin.execute(
                text(
                    "INSERT INTO projects (tenant_id, code, name, status) "
                    "VALUES (:t, :c, :c, 'active') ON CONFLICT DO NOTHING"
                ),
                {"t": tenant_id, "c": code},
            )
        admin.commit()
        project_a = admin.execute(
            text("SELECT id FROM projects WHERE tenant_id = :t AND code = 'V41-P5'"),
            {"t": tenant_id},
        ).scalar_one()
        project_b = admin.execute(
            text("SELECT id FROM projects WHERE tenant_id = :t AND code = 'V41-P5B'"),
            {"t": tenant_id},
        ).scalar_one()

    with admin_session_factory() as session:
        set_tenant_context(session, tenant_id)
        equip = session.execute(
            text(
                "INSERT INTO equipment (tenant_id, project_id, code, name, category, "
                "quantity, status) "
                "VALUES (:t, :p, 'EQ-V41', 'Camera A', 'equipment', 1, 'planned') "
                "RETURNING id"
            ),
            {"t": tenant_id, "p": project_a},
        ).scalar_one()
        point = session.execute(
            text(
                "INSERT INTO location_points (tenant_id, project_id, code, name, status) "
                "VALUES (:t, :pb, 'PT-V41', 'Point in B', 'open') RETURNING id"
            ),
            {"t": tenant_id, "pb": project_b},
        ).scalar_one()
        session.commit()

        # Same tenant, equipment in A, point in B: the composite FKs must reject.
        with pytest.raises(IntegrityError):
            session.execute(
                text(
                    "INSERT INTO equipment_point_bindings "
                    "(tenant_id, project_id, equipment_id, point_id, quantity) "
                    "VALUES (:t, :p, :e, :pt, 1)"
                ),
                {"t": tenant_id, "p": project_a, "e": equip, "pt": point},
            )
        session.rollback()


# ---------------------------------------------------------------------------
# P2-02: concurrent attachment creation must not produce duplicate active links.
# ---------------------------------------------------------------------------

def test_p2_02_concurrent_attachment_single_active_link(client, tenant_a):
    from app.core.security import hash_password  # noqa: F401  (import sanity)

    headers = tenant_a["headers"]
    project = create_project(client, headers, code="V41-P202")
    task = _task(client, headers, project["id"], code="T-ATT")

    upload = client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": ("evidence.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
        data={"project_id": project["id"]},
    )
    assert upload.status_code in (200, 201), upload.text
    file_id = upload.json()["id"]

    results: list[int] = []
    barrier = threading.Barrier(2)

    def attach():
        barrier.wait()
        resp = client.post(
            f"/api/v1/projects/{project['id']}/attachments",
            headers=headers,
            json={
                "entity_type": "construction_task",
                "entity_id": task["id"],
                "file_id": file_id,
                "evidence_kind": "site_photo",
            },
        )
        results.append(resp.status_code)

    threads = [threading.Thread(target=attach) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # Both responses must be successful business responses (201/200/409);
    # no 500s. At most one active link must exist afterwards.
    assert all(code in (200, 201, 409) for code in results), results
    listing = client.get(
        f"/api/v1/projects/{project['id']}/attachments",
        headers=headers,
        params={"entity_type": "construction_task", "entity_id": task["id"]},
    )
    assert listing.status_code == 200, listing.text
    active = [a for a in listing.json() if a["file_id"] == file_id]
    assert len(active) <= 1, f"P2-02 reproduced: duplicate active attachments: {active}"
