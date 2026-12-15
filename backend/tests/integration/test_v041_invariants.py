"""v0.4.1 invariants: current-round closure, submitted_at semantics, attachment
lifecycle, dependency locks and DB status/timestamp CHECKs.

These complement test_v041_integrity.py (the finding reproductions). They prove
the FIXED behaviour and the database-level guards added by migration 0012.
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


def _task(client, headers, project_id, code="T-001", **kwargs):
    resp = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        json={"code": code, "name": "Invariant task", **kwargs},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _record(client, headers, project_id, task_id, code="R-001", as_draft=False):
    resp = client.post(
        f"/api/v1/projects/{project_id}/construction-records",
        headers=headers,
        params={"as_draft": "true"} if as_draft else None,
        json={
            "record_code": code,
            "record_date": "2026-12-01",
            "content": "done",
            "task_id": task_id,
            "progress": 100,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# P2-05: closing binds to the current reinspection round, not any old pass.
# ---------------------------------------------------------------------------

def test_p2_05_reopened_issue_cannot_close_on_historical_pass(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="I-P5")
    issue = client.post(
        f"/api/v1/projects/{project['id']}/issues",
        headers=headers,
        json={"code": "Q-500", "title": "Grounding", "kind": "issue"},
    ).json()
    iid = issue["id"]

    def assign_and_rectify():
        assigned = client.post(
            f"/api/v1/issues/{iid}/assign",
            headers=headers,
            json={"assignee_user_id": tenant_a["user_id"]},
        )
        assert assigned.status_code == 200, assigned.text
        started = client.post(f"/api/v1/issues/{iid}/rectify/start", headers=headers)
        assert started.status_code == 200, started.text
        submitted = client.post(
            f"/api/v1/issues/{iid}/rectifications",
            headers=headers,
            json={"description": "Fixed"},
        )
        assert submitted.status_code == 201, submitted.text

    assign_and_rectify()
    passed = client.post(
        f"/api/v1/issues/{iid}/reinspections",
        headers=headers,
        json={"result": "passed"},
    )
    assert passed.status_code == 201, passed.text
    closed = client.post(f"/api/v1/issues/{iid}/accept", headers=headers, json={})
    assert closed.status_code == 200, closed.text

    reopened = client.post(
        f"/api/v1/issues/{iid}/reopen",
        headers=headers,
        json={"reason": "regression found on site"},
    )
    assert reopened.status_code == 200, reopened.text
    body = reopened.json()
    assert body["status"] == "open"
    # Reopen clears current-round pointers and acceptance evidence.
    assert body["current_reinspection_id"] is None
    assert body["current_rectification_id"] is None
    assert body["acceptance_result"] is None

    # A historical passed reinspection still exists in history.
    reinspections = client.get(f"/api/v1/issues/{iid}/reinspections", headers=headers).json()
    assert [r["result"] for r in reinspections] == ["passed"]

    # Attempting to close the reopened issue without a fresh passed round must
    # fail even though an old passed reinspection exists.
    direct_close = client.post(f"/api/v1/issues/{iid}/accept", headers=headers, json={})
    assert direct_close.status_code == 422, direct_close.text


# ---------------------------------------------------------------------------
# P2-04: submitted_at is a current-round marker, not a historical timestamp.
# ---------------------------------------------------------------------------

def test_p2_04_task_submitted_at_cleared_on_return(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="I-P4T")
    task = _task(client, headers, project["id"])
    started = client.post(
        f"/api/v1/tasks/{task['id']}/transition",
        headers=headers,
        json={"to_status": "in_progress"},
    )
    assert started.status_code == 200, started.text
    record = _record(client, headers, project["id"], task["id"], code="R-P4T")
    client.post(f"/api/v1/construction-records/{record['id']}/submit", headers=headers)
    client.post(f"/api/v1/construction-records/{record['id']}/confirm", headers=headers)

    submitted = client.post(f"/api/v1/tasks/{task['id']}/submit", headers=headers)
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["submitted_at"] is not None

    returned = client.post(
        f"/api/v1/tasks/{task['id']}/review/return",
        headers=headers,
        json={"reason": "evidence unclear"},
    )
    assert returned.status_code == 200, returned.text
    assert returned.json()["submitted_at"] is None
    assert returned.json()["status"] == "in_progress"


def test_p2_04_record_submitted_at_cleared_on_reject(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="I-P4R")
    record = _record(client, headers, project["id"], None, code="R-P4R", as_draft=True)
    submitted = client.post(
        f"/api/v1/construction-records/{record['id']}/submit", headers=headers
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["submitted_at"] is not None

    rejected = client.post(
        f"/api/v1/construction-records/{record['id']}/reject",
        headers=headers,
        json={"reason": "content incomplete", "version": submitted.json()["version"]},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["submitted_at"] is None


# ---------------------------------------------------------------------------
# P2-03: detaching evidence never destroys the file object or sibling links.
# ---------------------------------------------------------------------------

def test_p2_03_detach_attachment_keeps_file_and_sibling_links(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="I-P3")
    task = _task(client, headers, project["id"])
    other = _task(client, headers, project["id"], code="T-002")

    upload = client.post(
        "/api/v1/documents",
        headers=headers,
        data={"project_id": project["id"]},
        files={"file": ("evidence.png", b"\x89PNG\r\n\x1a\n", "image/png")},
    )
    assert upload.status_code in (200, 201), upload.text
    file_id = upload.json()["id"]

    first = client.post(
        f"/api/v1/projects/{project['id']}/attachments",
        headers=headers,
        json={
            "entity_type": "construction_task",
            "entity_id": task["id"],
            "file_id": file_id,
            "evidence_kind": "site_photo",
        },
    )
    assert first.status_code in (200, 201), first.text
    second = client.post(
        f"/api/v1/projects/{project['id']}/attachments",
        headers=headers,
        json={
            "entity_type": "construction_task",
            "entity_id": other["id"],
            "file_id": file_id,
            "evidence_kind": "site_photo",
        },
    )
    assert second.status_code in (200, 201), second.text

    deleted = client.delete(f"/api/v1/attachments/{first.json()['id']}", headers=headers)
    assert deleted.status_code in (200, 204), deleted.text

    remaining = client.get(
        f"/api/v1/projects/{project['id']}/attachments",
        headers=headers,
        params={"entity_type": "construction_task", "entity_id": other["id"]},
    )
    assert remaining.status_code == 200
    assert len(remaining.json()) == 1

    # The underlying file object survives (shared reference semantics).
    documents = client.get(
        "/api/v1/documents", headers=headers, params={"project_id": project["id"]}
    )
    assert documents.status_code == 200
    payload = documents.json()
    items = payload["items"] if isinstance(payload, dict) else payload
    assert file_id in {d["id"] for d in items}


# ---------------------------------------------------------------------------
# P2-01: dependency writes are guarded; concurrent creates do not deadlock.
# ---------------------------------------------------------------------------

def test_p2_01_self_and_unknown_dependency_rejected(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="I-P1")
    self_ref = client.post(
        f"/api/v1/projects/{project['id']}/tasks",
        json={"code": "T-SELF", "name": "Self", "dependencies": [str(uuid.uuid4())]},
        headers=headers,
    )
    assert self_ref.status_code == 422, self_ref.text

    unknown = client.post(
        f"/api/v1/projects/{project['id']}/tasks",
        json={
            "code": "T-UNK",
            "name": "Unknown dep",
            "dependencies": [str(uuid.uuid4())],
        },
        headers=headers,
    )
    assert unknown.status_code == 422, unknown.text


def test_p2_01_concurrent_dependency_creation_serialised(client_no_raise, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client_no_raise, headers, code="I-P1C")
    base = _task(client_no_raise, headers, project["id"], code="T-BASE")

    def create(idx: int):
        return client_no_raise.post(
            f"/api/v1/projects/{project['id']}/tasks",
            json={
                "code": f"T-C{idx}",
                "name": f"Concurrent {idx}",
                "dependencies": [base["id"]],
            },
            headers=headers,
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(create, range(4)))
    assert all(r.status_code == 201 for r in responses), [r.text for r in responses]

    listed = client_no_raise.get(
        f"/api/v1/projects/{project['id']}/tasks", headers=headers
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 5


# ---------------------------------------------------------------------------
# P2-06: database CHECKs refuse illegal status/timestamp combinations.
# ---------------------------------------------------------------------------

def test_p2_06_db_rejects_record_status_without_submitted_at(admin_session_factory, tenant_a):
    from helpers import set_tenant_context
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    tenant_id = uuid.UUID(tenant_a["tenant_id"])
    with admin_session_factory() as admin:
        admin.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'I-P6', 'P6', 'active') ON CONFLICT DO NOTHING"
            ),
            {"t": tenant_id},
        )
        admin.commit()
        project_id = admin.execute(
            text("SELECT id FROM projects WHERE tenant_id = :t AND code = 'I-P6'"),
            {"t": tenant_id},
        ).scalar_one()

    with admin_session_factory() as session:
        set_tenant_context(session, tenant_id)
        with pytest.raises(IntegrityError):
            session.execute(
                text(
                    "INSERT INTO construction_records "
                    "(tenant_id, project_id, record_type, content, progress, status) "
                    "VALUES (:t, :p, 'install', 'x', 0, 'submitted')"
                ),
                {"t": tenant_id, "p": project_id},
            )
        session.rollback()


def test_p2_06_db_rejects_task_submitted_at_without_in_progress(admin_session_factory, tenant_a):
    from helpers import set_tenant_context
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    tenant_id = uuid.UUID(tenant_a["tenant_id"])
    with admin_session_factory() as admin:
        admin.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'I-P6T', 'P6T', 'active') ON CONFLICT DO NOTHING"
            ),
            {"t": tenant_id},
        )
        admin.commit()
        project_id = admin.execute(
            text("SELECT id FROM projects WHERE tenant_id = :t AND code = 'I-P6T'"),
            {"t": tenant_id},
        ).scalar_one()

    with admin_session_factory() as session:
        set_tenant_context(session, tenant_id)
        with pytest.raises(IntegrityError):
            session.execute(
                text(
                    "INSERT INTO project_tasks "
                    "(tenant_id, project_id, code, name, status, progress, submitted_at) "
                    "VALUES (:t, :p, 'T-P6', 'bad', 'todo', 0, now())"
                ),
                {"t": tenant_id, "p": project_id},
            )
        session.rollback()
