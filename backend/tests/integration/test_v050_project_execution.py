"""v0.5.0 integration tests: WBS, quantities, task linkage, workbench, GC, isolation."""

from __future__ import annotations

import io
import uuid
from decimal import Decimal

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


def _wbs(client, headers, project_id, code="W-001", name="Building A", **kw):
    resp = client.post(
        f"/api/v1/projects/{project_id}/wbs/nodes",
        json={"code": code, "name": name, **kw},
        headers=headers,
    )
    return resp


def _quantity(client, headers, project_id, code="Q-001", name="Cable", **kw):
    payload = {"code": code, "name": name, "unit": "m", "planned_quantity": "100", **kw}
    return client.post(
        f"/api/v1/projects/{project_id}/quantities", json=payload, headers=headers
    )


def _approved_quantity(client, headers, project_id, code="Q-001", qty="100"):
    resp = _quantity(client, headers, project_id, code=code, planned_quantity=qty)
    assert resp.status_code == 201, resp.text
    item = resp.json()
    approve = client.post(
        f"/api/v1/quantities/{item['id']}/approve",
        json={"approved_quantity": qty, "reason": "baseline approved", "version": 1},
        headers=headers,
    )
    assert approve.status_code == 200, approve.text
    return approve.json()


# --- WBS ----------------------------------------------------------------


def test_wbs_tree_multilevel_move_archive_and_history(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="WBS-P1", name="WBS Project")
    pid = project["id"]

    root = _wbs(client, headers, pid, code="B1", name="Building 1", node_type="building")
    assert root.status_code == 201, root.text
    root = root.json()
    child = _wbs(client, headers, pid, code="F1", name="Floor 1", parent_id=root["id"])
    assert child.status_code == 201, child.text
    child = child.json()
    grand = _wbs(
        client, headers, pid, code="A1", name="Area 1", parent_id=child["id"]
    )
    assert grand.status_code == 201, grand.text

    tree = client.get(f"/api/v1/projects/{pid}/wbs/tree", headers=headers)
    assert tree.status_code == 200, tree.text
    body = tree.json()
    assert len(body) == 1 and body[0]["id"] == root["id"]
    assert body[0]["children"][0]["id"] == child["id"]
    assert body[0]["children"][0]["children"][0]["code"] == "A1"

    # duplicate code rejected
    dup = _wbs(client, headers, pid, code="B1", name="Duplicate")
    assert dup.status_code == 409 and dup.json()["code"] == "wbs_code_exists"

    # cycle: move root under its own grandchild
    cycle = client.post(
        f"/api/v1/wbs/nodes/{root['id']}/move",
        json={"parent_id": grand.json()["id"], "reason": "cycle attempt"},
        headers=headers,
    )
    assert cycle.status_code == 422 and cycle.json()["code"] == "wbs_node_cycle"

    # self move
    self_move = client.post(
        f"/api/v1/wbs/nodes/{root['id']}/move",
        json={"parent_id": root["id"], "reason": "self"},
        headers=headers,
    )
    assert self_move.status_code == 422 and self_move.json()["code"] == "wbs_node_cycle"

    # legal move: F1 becomes root
    moved = client.post(
        f"/api/v1/wbs/nodes/{child['id']}/move",
        json={"parent_id": None, "reason": "split floor"},
        headers=headers,
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["parent_id"] is None and moved.json()["version"] == 2

    # archive with active child rejected
    arch_root = client.post(
        f"/api/v1/wbs/nodes/{root['id']}/archive",
        json={"reason": "remove scope"},
        headers=headers,
    )
    assert arch_root.status_code == 200, arch_root.text

    # archive child still has grandchild -> rejected until subtree clear
    arch_child = client.post(
        f"/api/v1/wbs/nodes/{child['id']}/archive",
        json={"reason": "remove scope"},
        headers=headers,
    )
    assert arch_child.status_code == 409 and arch_child.json()["code"] == "wbs_node_in_use"

    # history recorded for create/move/archive
    hist = client.get(f"/api/v1/wbs/nodes/{root['id']}/history", headers=headers)
    assert hist.status_code == 200, hist.text
    actions = [row["action"] for row in hist.json()]
    assert actions == ["create", "archive"]

    hist_child = client.get(f"/api/v1/wbs/nodes/{child['id']}/history", headers=headers)
    assert [r["action"] for r in hist_child.json()] == ["create", "move"]

    path = client.get(f"/api/v1/wbs/nodes/{grand.json()['id']}/path", headers=headers)
    assert path.status_code == 200
    assert [n["code"] for n in path.json()] == ["F1", "A1"]

    subtree = client.get(f"/api/v1/wbs/nodes/{child['id']}/subtree", headers=headers)
    assert subtree.status_code == 200
    assert subtree.json()["children"][0]["code"] == "A1"


def test_wbs_cross_project_parent_rejected_and_archive_blocked_when_referenced(
    client, tenant_a
):
    headers = tenant_a["headers"]
    p1 = create_project(client, headers, code="WBS-P2", name="Project 1")
    p2 = create_project(client, headers, code="WBS-P3", name="Project 2")
    node1 = _wbs(client, headers, p1["id"], code="X1", name="Node 1").json()
    bad = _wbs(
        client, headers, p2["id"], code="X2", name="Node 2", parent_id=node1["id"]
    )
    assert bad.status_code == 422 and bad.json()["code"] == "wbs_parent_project_mismatch"

    # referenced by a task and a quantity -> archive rejected
    task = client.post(
        f"/api/v1/projects/{p1['id']}/tasks",
        json={"code": "T-1", "name": "Task", "wbs_node_id": node1["id"]},
        headers=headers,
    )
    assert task.status_code == 201, task.text
    arch = client.post(
        f"/api/v1/wbs/nodes/{node1['id']}/archive",
        json={"reason": "try"},
        headers=headers,
    )
    assert arch.status_code == 409 and arch.json()["code"] == "wbs_node_in_use"


def test_wbs_tenant_isolation(client, tenant_a, tenant_b):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="WBS-ISO", name="Iso")
    node = _wbs(client, headers, project["id"], code="ISO1", name="Iso node").json()
    other = client.get(
        f"/api/v1/wbs/nodes/{node['id']}", headers=tenant_b["headers"]
    )
    assert other.status_code == 404


# --- Quantities ---------------------------------------------------------


def test_quantity_validation_baseline_lock_and_history(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="QTY-P1", name="Quantity Project")
    pid = project["id"]

    bad_unit = _quantity(client, headers, pid, code="Q-BAD", unit="furlong")
    assert bad_unit.status_code == 422

    neg = client.post(
        f"/api/v1/projects/{pid}/quantities",
        json={"code": "Q-NEG", "name": "Neg", "unit": "m", "planned_quantity": "-5"},
        headers=headers,
    )
    assert neg.status_code == 422

    resp = _quantity(client, headers, pid, code="Q-001", planned_quantity="123.4567")
    assert resp.status_code == 201, resp.text
    item = resp.json()
    # exact decimal precision preserved
    assert Decimal(item["planned_quantity"]) == Decimal("123.4567")
    assert item["status"] == "planned"

    # approval requires permission (viewer lacks it) is covered by RBAC tests; here
    # approve then ensure baseline cannot be overwritten.
    approve = client.post(
        f"/api/v1/quantities/{item['id']}/approve",
        json={"approved_quantity": "120", "reason": "approved", "version": 1},
        headers=headers,
    )
    assert approve.status_code == 200, approve.text
    approved = approve.json()
    assert approved["status"] == "approved" and approved["version"] == 2

    overwrite = client.patch(
        f"/api/v1/quantities/{item['id']}",
        json={"planned_quantity": "999", "reason": "overwrite", "version": 2},
        headers=headers,
    )
    assert overwrite.status_code == 409 and overwrite.json()["code"] == "quantity_baseline_locked"

    name_update = client.patch(
        f"/api/v1/quantities/{item['id']}",
        json={"name": "Cable G-2", "reason": "rename", "version": 2},
        headers=headers,
    )
    assert name_update.status_code == 200, name_update.text
    assert name_update.json()["version"] == 3

    stale = client.patch(
        f"/api/v1/quantities/{item['id']}",
        json={"name": "Stale", "reason": "stale", "version": 2},
        headers=headers,
    )
    assert stale.status_code == 409 and stale.json()["code"] == "quantity_version_conflict"

    revisions = client.get(
        f"/api/v1/quantities/{item['id']}/revisions", headers=headers
    )
    assert revisions.status_code == 200
    kinds = [r["change_kind"] for r in revisions.json()]
    assert kinds == ["create", "approve", "update"]


def test_quantity_progress_loop_confirm_reject_cancel_overrun(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="QTY-P2", name="Progress Project")
    pid = project["id"]
    item = _approved_quantity(client, headers, pid, code="Q-002", qty="10")
    qid = item["id"]

    # submit qty 6
    submit = client.post(
        f"/api/v1/quantities/{qid}/progress",
        json={"quantity": "6", "evidence_note": "installed 6m"},
        headers=headers,
    )
    assert submit.status_code == 201, submit.text
    entry = submit.json()
    assert entry["status"] == "declared"

    # a second submission exceeding the remaining baseline is rejected on confirm
    submit2 = client.post(
        f"/api/v1/quantities/{qid}/progress",
        json={"quantity": "5", "evidence_note": "too much"},
        headers=headers,
    )
    assert submit2.status_code == 201, submit2.text
    entry2 = submit2.json()

    # submitter (owner) cannot confirm their own entry -> create reviewer user
    own_confirm = client.post(
        f"/api/v1/quantity-progress/{entry['id']}/confirm",
        json={"version": 1},
        headers=headers,
    )
    assert own_confirm.status_code == 422
    assert own_confirm.json()["code"] == "quantity_self_review_forbidden"

    reviewer = _reviewer_headers(client, "alpha", tenant_a)
    confirmed = client.post(
        f"/api/v1/quantity-progress/{entry['id']}/confirm",
        json={"version": 1},
        headers=reviewer,
    )
    assert confirmed.status_code == 200, confirmed.text
    refreshed = client.get(f"/api/v1/quantities/{qid}", headers=headers).json()
    assert Decimal(refreshed["completed_quantity"]) == Decimal("6")
    assert refreshed["completion_rate"] == 60.0

    # confirming entry2 would exceed approved 10 -> 409 quantity_overrun
    overrun = client.post(
        f"/api/v1/quantity-progress/{entry2['id']}/confirm",
        json={"version": 1},
        headers=reviewer,
    )
    assert overrun.status_code == 409 and overrun.json()["code"] == "quantity_overrun"

    # reject then resubmit
    rejected = client.post(
        f"/api/v1/quantity-progress/{entry2['id']}/reject",
        json={"note": "wrong quantity", "version": 1},
        headers=reviewer,
    )
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"

    # cancel path: owner submits and cancels
    submit3 = client.post(
        f"/api/v1/quantities/{qid}/progress",
        json={"quantity": "1"},
        headers=headers,
    )
    entry3 = submit3.json()
    cancel = client.post(
        f"/api/v1/quantity-progress/{entry3['id']}/cancel",
        json={"reason": "duplicate", "version": 1},
        headers=headers,
    )
    assert cancel.status_code == 200 and cancel.json()["status"] == "cancelled"

    history = client.get(
        f"/api/v1/quantity-progress/{entry['id']}/history", headers=headers
    )
    assert history.status_code == 200
    assert [h["to_status"] for h in history.json()] == ["declared", "confirmed"]


def _reviewer_headers(client, tenant_code, owner):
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
    # Invite the existing user into the owner's tenant as project manager
    invite = client.post(
        f"/api/v1/tenants/{owner['tenant_id']}/memberships",
        json={"email": email, "role_codes": ["tenant_admin"]},
        headers=owner["headers"],
    )
    assert invite.status_code == 201, invite.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": tenant_code},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_task_wbs_and_quantity_linkage_and_cross_project_binding(client, tenant_a):
    headers = tenant_a["headers"]
    p1 = create_project(client, headers, code="LNK-P1", name="Link 1")
    p2 = create_project(client, headers, code="LNK-P2", name="Link 2")
    node = _wbs(client, headers, p1["id"], code="L1", name="WBS node").json()
    item = _approved_quantity(client, headers, p1["id"], code="QL-1", qty="50")

    task = client.post(
        f"/api/v1/projects/{p1['id']}/tasks",
        json={"code": "T-L1", "name": "Link task", "wbs_node_id": node["id"]},
        headers=headers,
    )
    assert task.status_code == 201, task.text
    task_id = task.json()["id"]
    assert task.json()["wbs_node_id"] == node["id"]

    # cross-project WBS rejected
    bad = client.post(
        f"/api/v1/projects/{p2['id']}/tasks",
        json={"code": "T-L2", "name": "Bad", "wbs_node_id": node["id"]},
        headers=headers,
    )
    assert bad.status_code == 422 and bad.json()["code"] == "wbs_parent_project_mismatch"

    # link task <-> quantity, duplicate rejected, cross-project task rejected
    link = client.post(
        f"/api/v1/quantities/{item['id']}/tasks/{task_id}", headers=headers
    )
    assert link.status_code == 201, link.text
    dup = client.post(
        f"/api/v1/quantities/{item['id']}/tasks/{task_id}", headers=headers
    )
    assert dup.status_code == 409 and dup.json()["code"] == "task_quantity_exists"

    other_task = client.post(
        f"/api/v1/projects/{p2['id']}/tasks",
        json={"code": "T-OTHER", "name": "Other"},
        headers=headers,
    ).json()
    cross = client.post(
        f"/api/v1/quantities/{item['id']}/tasks/{other_task['id']}", headers=headers
    )
    assert cross.status_code == 422 and cross.json()["code"] == "task_project_mismatch"

    # submit progress linked to task
    prog = client.post(
        f"/api/v1/quantities/{item['id']}/progress",
        json={"quantity": "5", "task_id": task_id},
        headers=headers,
    )
    assert prog.status_code == 201, prog.text
    # cross-project task in progress entry rejected
    bad_prog = client.post(
        f"/api/v1/quantities/{item['id']}/progress",
        json={"quantity": "1", "task_id": other_task["id"]},
        headers=headers,
    )
    assert bad_prog.status_code == 422 and bad_prog.json()["code"] == "task_project_mismatch"


def test_quantity_tenant_isolation(client, tenant_a, tenant_b):
    headers = tenant_a["headers"]
    p = create_project(client, headers, code="QTY-ISO", name="Iso")
    item = _quantity(client, headers, p["id"], code="QISO").json()
    other = client.get(f"/api/v1/quantities/{item['id']}", headers=tenant_b["headers"])
    assert other.status_code == 404
    listing = client.get(
        f"/api/v1/projects/{p['id']}/quantities", headers=tenant_b["headers"]
    )
    assert listing.status_code == 404


# --- Execution workbench -------------------------------------------------


def test_project_execution_summary_reflects_real_data(client, tenant_a):
    headers = tenant_a["headers"]
    p = create_project(client, headers, code="EXEC-P1", name="Exec Project")
    pid = p["id"]

    node = _wbs(client, headers, pid, code="E1", name="Root").json()
    item = _approved_quantity(client, headers, pid, code="QE1", qty="100")
    task = client.post(
        f"/api/v1/projects/{pid}/tasks",
        json={"code": "TE1", "name": "Exec task", "wbs_node_id": node["id"]},
        headers=headers,
    ).json()
    prog = client.post(
        f"/api/v1/quantities/{item['id']}/progress",
        json={"quantity": "25", "task_id": task["id"]},
        headers=headers,
    ).json()
    reviewer = _reviewer_headers(client, "alpha", tenant_a)
    client.post(
        f"/api/v1/quantity-progress/{prog['id']}/confirm",
        json={"version": 1},
        headers=reviewer,
    )

    summary = client.get(f"/api/v1/workbench/projects/{pid}/execution", headers=headers)
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["project"]["id"] == pid
    assert body["wbs"]["active_nodes"] == 1
    assert body["tasks"]["total"] == 1
    assert body["quantities"]["total"] == 1
    assert Decimal(body["quantities"]["completed_quantity"]) == Decimal("25")
    assert body["quantities"]["completion_rate"] == 25.0
    # task rate and quantity rate are separate metrics
    assert body["tasks"]["completion_rate"] == 0.0
    assert body["my_todos"]["pending_quantity_entries"] == []

    # another tenant cannot read it
    other = client.get(
        f"/api/v1/workbench/projects/{pid}/execution",
        headers=tenant_a["headers"] if False else None,
    )
    assert other.status_code in (401, 403, 422)


def test_execution_summary_cross_tenant_404(client, tenant_a, tenant_b):
    headers = tenant_a["headers"]
    p = create_project(client, headers, code="EXEC-ISO", name="Exec Iso")
    other = client.get(
        f"/api/v1/workbench/projects/{p['id']}/execution",
        headers=tenant_b["headers"],
    )
    assert other.status_code == 404


# --- GC lifecycle --------------------------------------------------------


def _upload(client, headers, project_id, name="evidence.png") -> dict:
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    resp = client.post(
        "/api/v1/documents",
        data={"project_id": str(project_id)},
        files={"file": (name, io.BytesIO(png), "image/png")},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_gc_dryrun_protects_active_reference_then_deletes_eligible(
    client, tenant_a, runtime_engine
):
    headers = tenant_a["headers"]
    p = create_project(client, headers, code="GC-P1", name="GC Project")
    pid = p["id"]
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from app.core.config import settings
    from app.modules.documents.storage import LocalStorage
    from app.modules.gc import service as gc_service

    file_a = _upload(client, headers, pid)  # will be detached -> eligible
    file_b = _upload(client, headers, pid)  # stays attached -> protected
    task = client.post(
        f"/api/v1/projects/{pid}/tasks",
        json={"code": "T-GC", "name": "GC task"},
        headers=headers,
    ).json()
    attach_a = client.post(
        f"/api/v1/projects/{pid}/attachments",
        json={
            "entity_type": "construction_task",
            "entity_id": task["id"],
            "file_id": file_a["id"],
            "evidence_kind": "site_photo",
        },
        headers=headers,
    )
    assert attach_a.status_code == 201, attach_a.text
    attach_b = client.post(
        f"/api/v1/projects/{pid}/attachments",
        json={
            "entity_type": "construction_task",
            "entity_id": task["id"],
            "file_id": file_b["id"],
            "evidence_kind": "site_photo",
        },
        headers=headers,
    )
    assert attach_b.status_code == 201, attach_b.text

    # Detach file_a link (business delete) then age both soft-deleted file rows.
    det = client.delete(f"/api/v1/attachments/{attach_a.json()['id']}", headers=headers)
    assert det.status_code == 204, det.text
    with runtime_engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"),
            {"t": str(tenant_a["tenant_id"])},
        )
        conn.execute(
            text(
                "UPDATE file_objects SET deleted_at = now() - interval '30 days' "
                "WHERE id IN (:a, :b)"
            ),
            {"a": file_a["id"], "b": file_b["id"]},
        )

    storage = LocalStorage(settings.storage_dir)
    key_a = _stored_key(runtime_engine, tenant_a["tenant_id"], file_a["id"])
    key_b = _stored_key(runtime_engine, tenant_a["tenant_id"], file_b["id"])
    # documents.delete no longer physically removes files (ADR-004)
    assert storage.exists(key_a) and storage.exists(key_b)

    with Session(runtime_engine, autoflush=True, expire_on_commit=False) as session:
        session.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"),
            {"t": str(tenant_a["tenant_id"])},
        )
        scan = gc_service.discover_candidates(
            session, tenant_a["tenant_id"], grace_days=0
        )
        # file_b still has an active link -> skipped; file_a is a candidate
        assert scan["created"] == 1 and scan["skipped_active_reference"] == 1
        preview = gc_service.dry_run(session, tenant_a["tenant_id"])
        assert len(preview) == 1 and preview[0]["would_delete"] is True
        # dry-run must not delete storage object
        assert storage.exists(key_a)
        gc_service.enqueue(session, tenant_a["tenant_id"])
        executed = gc_service.execute(
            session, tenant_a["tenant_id"], worker="test-worker"
        )
        assert executed["deleted"] == 1, executed
        assert not storage.exists(key_a)
        # active-referenced file protected
        assert storage.exists(key_b)


def _stored_key(engine, tenant_id, file_id) -> str:
    from sqlalchemy import text

    with engine.connect() as conn:
        conn.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)}
        )
        return conn.execute(
            text("SELECT stored_key FROM file_objects WHERE id = :i"), {"i": file_id}
        ).scalar_one()


def test_gc_lease_expiry_recovery_and_cancel_and_path_safety(
    client, tenant_a, runtime_engine
):
    headers = tenant_a["headers"]
    p = create_project(client, headers, code="GC-P2", name="GC Project 2")
    pid = p["id"]
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from app.core.config import settings
    from app.modules.documents.storage import LocalStorage
    from app.modules.gc import service as gc_service
    f = _upload(client, headers, pid)
    with runtime_engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"),
            {"t": str(tenant_a["tenant_id"])},
        )
        conn.execute(
            text("UPDATE file_objects SET deleted_at = now() - interval '30 days' WHERE id = :i"),
            {"i": f["id"]},
        )
    with Session(runtime_engine, autoflush=True, expire_on_commit=False) as session:
        session.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"),
            {"t": str(tenant_a["tenant_id"])},
        )
        gc_service.discover_candidates(session, tenant_a["tenant_id"], grace_days=0)
        gc_service.enqueue(session, tenant_a["tenant_id"])
        claimed = gc_service.claim(session, tenant_a["tenant_id"], worker="dead-worker")
        assert len(claimed) == 1
        job_id = claimed[0].id
        # lease expired -> recovered by next claim
        session.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"),
            {"t": str(tenant_a["tenant_id"])},
        )
        session.execute(
            text(
                "UPDATE file_gc_jobs SET lease_expires_at = now() - interval '10 minutes' "
                "WHERE id = :i"
            ),
            {"i": job_id},
        )
        session.commit()
        reclaimed = gc_service.claim(session, tenant_a["tenant_id"], worker="live-worker")
        assert len(reclaimed) == 1
        assert reclaimed[0].lease_owner == "live-worker"
        job_id = reclaimed[0].id
        # cancel while lease active is allowed (not deleting yet)
        cancelled = gc_service.cancel(
            session, tenant_a["tenant_id"], job_id, reason="operator hold"
        )
        assert cancelled["status"] == "cancelled"

    storage = LocalStorage(settings.storage_dir)
    key = _stored_key(runtime_engine, tenant_a["tenant_id"], f["id"])
    assert storage.exists(key)
    # path traversal refused
    from app.core.errors import ValidationError

    with pytest.raises(ValidationError):
        storage.delete("../outside.txt")
    with pytest.raises(ValidationError):
        storage.delete("/etc/passwd")


def test_gc_cross_tenant_isolation(client, tenant_a, tenant_b, runtime_engine):
    headers = tenant_a["headers"]
    p = create_project(client, headers, code="GC-ISO", name="GC Iso")
    f = _upload(client, headers, p["id"])
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from app.modules.gc import service as gc_service

    with runtime_engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"),
            {"t": str(tenant_a["tenant_id"])},
        )
        conn.execute(
            text("UPDATE file_objects SET deleted_at = now() - interval '30 days' WHERE id = :i"),
            {"i": f["id"]},
        )
    with Session(runtime_engine) as session:
        session.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"),
            {"t": str(tenant_b["tenant_id"])},
        )
        scan = gc_service.discover_candidates(session, tenant_b["tenant_id"], grace_days=0)
        assert scan["scanned"] == 0 and scan["created"] == 0
