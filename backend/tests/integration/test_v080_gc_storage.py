"""v0.8.0 GC concurrency/protection and storage reconciliation regressions."""

from __future__ import annotations

import threading
import uuid

import pytest
from helpers import create_project
from sqlalchemy import text
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _upload(client, headers, project_id):
    resp = client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": ("evidence.png", PNG, "image/png")},
        data={"project_id": str(project_id)},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _stored_key(engine, tenant_id, file_id) -> str:
    with engine.connect() as conn:
        conn.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)}
        )
        return conn.execute(
            text("SELECT stored_key FROM file_objects WHERE id = :i"), {"i": file_id}
        ).scalar_one()


def _soft_delete_and_age(engine, tenant_id, file_id, *, days=30):
    with engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)}
        )
        conn.execute(
            text(
                "UPDATE file_objects SET deleted_at = now() - make_interval(days => :d), "
                "status = 'deleted' WHERE id = :i"
            ),
            {"i": file_id, "d": days},
        )


def test_gc_marks_referenced_job_protected_and_never_deletes(client, tenant_a, runtime_engine):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="GC-PROT")
    pid = project["id"]
    task = client.post(
        f"/api/v1/projects/{pid}/tasks", headers=headers, json={"code": "T-G", "name": "G"}
    ).json()
    file = _upload(client, headers, pid)
    fid = file["id"]
    att = client.post(
        f"/api/v1/projects/{pid}/attachments",
        headers=headers,
        json={
            "entity_type": "construction_task",
            "entity_id": task["id"],
            "file_id": fid,
            "evidence_kind": "site_photo",
        },
    )
    assert att.status_code == 201, att.text
    _soft_delete_and_age(runtime_engine, tenant_a["tenant_id"], fid)

    from app.modules.documents.storage import get_storage
    from app.modules.gc import service as gc_service

    storage = get_storage()
    key = _stored_key(runtime_engine, tenant_a["tenant_id"], fid)
    assert storage.exists(key)

    with Session(runtime_engine, expire_on_commit=False) as session:
        session.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"),
            {"t": str(tenant_a["tenant_id"])},
        )
        scan = gc_service.discover_candidates(session, tenant_a["tenant_id"], grace_days=0)
        assert scan["skipped_active_reference"] == 1
        assert scan["created"] == 0
        assert scan["protected"] == 1
        # Force a candidate job that bypassed discovery, then execute: the
        # execution-time re-check must still protect the file.
        session.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"),
            {"t": str(tenant_a["tenant_id"])},
        )
        session.execute(
            text("UPDATE file_gc_jobs SET status = 'pending' WHERE file_object_id = :i"),
            {"i": fid},
        )
        session.commit()
        result = gc_service.execute(session, tenant_a["tenant_id"], worker="w1")
        assert result["deleted"] == 0, result
        assert result["protected"] == 1, result
        assert storage.exists(key)
        assert _stored_key(runtime_engine, tenant_a["tenant_id"], fid) == key
        runs = gc_service.last_runs(session, tenant_a["tenant_id"])
        assert runs and runs[0]["protected"] == 1


def test_gc_idempotent_when_physical_object_missing(client, tenant_a, runtime_engine):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="GC-MISS")
    file = _upload(client, headers, project["id"])
    fid = file["id"]
    deleted = client.delete(f"/api/v1/documents/{fid}", headers=headers)
    assert deleted.status_code == 204

    from app.modules.documents.storage import get_storage
    from app.modules.gc import service as gc_service

    storage = get_storage()
    key = _stored_key(runtime_engine, tenant_a["tenant_id"], fid)
    storage.delete(key)
    assert not storage.exists(key)

    with Session(runtime_engine, expire_on_commit=False) as session:
        session.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"),
            {"t": str(tenant_a["tenant_id"])},
        )
        gc_service.discover_candidates(session, tenant_a["tenant_id"], grace_days=0)
        gc_service.enqueue(session, tenant_a["tenant_id"])
        first = gc_service.execute(session, tenant_a["tenant_id"], worker="w1")
        assert first["deleted"] == 1, first
        assert first["missing"] == 1, first
        # Second run: nothing left to claim, no error.
        second = gc_service.execute(session, tenant_a["tenant_id"], worker="w2")
        assert second["claimed"] == 0, second


def test_gc_failure_retry_on_permission_error_then_terminal(client, tenant_a, runtime_engine):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="GC-RETRY")
    file = _upload(client, headers, project["id"])
    fid = file["id"]
    assert client.delete(f"/api/v1/documents/{fid}", headers=headers).status_code == 204

    from app.modules.documents.storage import get_storage
    from app.modules.gc import service as gc_service

    storage = get_storage()
    key = _stored_key(runtime_engine, tenant_a["tenant_id"], fid)
    target = storage.root / key

    # Simulate a transient I/O failure by making delete raise OSError once.
    original_delete = storage.delete
    calls = {"n": 0}

    def flaky_delete(k: str) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("disk busy")
        original_delete(k)

    storage.delete = flaky_delete  # type: ignore[method-assign]
    try:
        with Session(runtime_engine, expire_on_commit=False) as session:
            session.execute(
                text("SELECT set_config('app.tenant_id', :t, true)"),
                {"t": str(tenant_a["tenant_id"])},
            )
            gc_service.discover_candidates(session, tenant_a["tenant_id"], grace_days=0)
            gc_service.enqueue(session, tenant_a["tenant_id"])
            failed_run = gc_service.execute(session, tenant_a["tenant_id"], worker="w1")
            assert failed_run["retried"] == 1 and failed_run["failed"] == 1, failed_run
            assert target.exists()
            session.execute(
                text("SELECT set_config('app.tenant_id', :t, true)"),
                {"t": str(tenant_a["tenant_id"])},
            )
            session.execute(
                text("UPDATE file_gc_jobs SET next_retry_at = now() - interval '1 minute'")
            )
            session.commit()
            retry_run = gc_service.execute(session, tenant_a["tenant_id"], worker="w2")
            assert retry_run["deleted"] == 1, retry_run
            assert not target.exists()
    finally:
        storage.delete = original_delete  # type: ignore[method-assign]


def test_gc_concurrent_workers_do_not_double_process(client, tenant_a, runtime_engine):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="GC-CONC")
    files = []
    for _ in range(4):
        f = _upload(client, headers, project["id"])
        assert client.delete(f"/api/v1/documents/{f['id']}", headers=headers).status_code == 204
        files.append(f["id"])

    from app.modules.documents.storage import get_storage
    from app.modules.gc import service as gc_service

    storage = get_storage()
    keys = [_stored_key(runtime_engine, tenant_a["tenant_id"], fid) for fid in files]

    with Session(runtime_engine, expire_on_commit=False) as session:
        session.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"),
            {"t": str(tenant_a["tenant_id"])},
        )
        gc_service.discover_candidates(session, tenant_a["tenant_id"], grace_days=0)
        gc_service.enqueue(session, tenant_a["tenant_id"])

    outcomes: list[dict[str, object]] = []
    lock = threading.Lock()

    def worker(name: str) -> None:
        with Session(runtime_engine, expire_on_commit=False) as session:
            session.execute(
                text("SELECT set_config('app.tenant_id', :t, true)"),
                {"t": str(tenant_a["tenant_id"])},
            )
            res = gc_service.execute(session, tenant_a["tenant_id"], worker=name, limit=10)
            with lock:
                outcomes.append(res)

    threads = [threading.Thread(target=worker, args=(f"w{i}",)) for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    total_deleted = sum(int(o["deleted"]) for o in outcomes)  # type: ignore[arg-type]
    assert total_deleted == len(files), outcomes
    assert all(not storage.exists(k) for k in keys)


def test_reconcile_detects_orphan_missing_and_sha_mismatch(client, tenant_a, runtime_engine):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="REC-1")
    pid = project["id"]
    ok_file = _upload(client, headers, pid)
    missing_file = _upload(client, headers, pid)
    corrupt_file = _upload(client, headers, pid)
    deleted_file = _upload(client, headers, pid)

    from app.modules.documents.reconcile import reconcile_storage
    from app.modules.documents.storage import get_storage

    storage = get_storage()
    missing_key = _stored_key(runtime_engine, tenant_a["tenant_id"], missing_file["id"])
    corrupt_key = _stored_key(runtime_engine, tenant_a["tenant_id"], corrupt_file["id"])
    deleted_key = _stored_key(runtime_engine, tenant_a["tenant_id"], deleted_file["id"])

    # Remove one physical object, corrupt another, delete one logically, add an orphan.
    storage.delete(missing_key)
    (storage.root / corrupt_key).write_bytes(PNG + b"tampered")
    deleted = client.delete(f"/api/v1/documents/{deleted_file['id']}", headers=headers)
    assert deleted.status_code == 204
    orphan_key = f"{tenant_a['tenant_id']}/2026/12/{uuid.uuid4().hex}.png"
    orphan_path = storage.root / orphan_key
    orphan_path.parent.mkdir(parents=True, exist_ok=True)
    orphan_path.write_bytes(PNG)
    # Another tenant's orphan must not be touched by tenant A.
    other_key = f"{uuid.uuid4()}/2026/12/{uuid.uuid4().hex}.png"
    other_path = storage.root / other_key
    other_path.parent.mkdir(parents=True, exist_ok=True)
    other_path.write_bytes(PNG)

    with Session(runtime_engine, expire_on_commit=False) as session:
        report = reconcile_storage(session, tenant_a["tenant_id"], repair=False)
    codes = {item["code"] for item in report.issues}
    assert "file_active_missing_bytes" in codes
    assert "sha256_mismatch" in codes
    assert "db_missing_physical_orphan" in codes
    assert "file_deleted_bytes_present" in codes
    assert report.dry_run is True
    # Read-only: nothing repaired, objects untouched.
    assert not report.repaired
    assert orphan_path.exists()
    assert (storage.root / corrupt_key).exists()

    # Repair mode: marks inconsistent active rows failed; orphan deleted only with flag.
    with Session(runtime_engine, expire_on_commit=False) as session:
        report2 = reconcile_storage(
            session,
            tenant_a["tenant_id"],
            repair=True,
            allow_orphan_delete=True,
        )
    assert report2.dry_run is False
    repaired_codes = {item["code"] for item in report2.repaired}
    assert "file_active_missing_bytes" in repaired_codes
    assert "sha256_mismatch" in repaired_codes
    assert "db_missing_physical_orphan" in repaired_codes
    assert not orphan_path.exists()
    # Other tenant object untouched.
    assert other_path.exists()
    # Reconcile never deletes the deleted file's bytes (that is GC's job).
    assert (storage.root / deleted_key).exists()
    # Corrupted/missing files are no longer downloadable.
    missing_dl = client.get(
        f"/api/v1/documents/{missing_file['id']}/download", headers=headers
    )
    assert missing_dl.status_code == 404
    corrupt_dl = client.get(
        f"/api/v1/documents/{corrupt_file['id']}/download", headers=headers
    )
    assert corrupt_dl.status_code == 404
    # Healthy file still downloadable.
    ok_dl = client.get(f"/api/v1/documents/{ok_file['id']}/download", headers=headers)
    assert ok_dl.status_code == 200

    # Idempotent re-run after repair: only remaining expected findings.
    with Session(runtime_engine, expire_on_commit=False) as session:
        report3 = reconcile_storage(session, tenant_a["tenant_id"], repair=False)
    codes3 = {item["code"] for item in report3.issues}
    assert "db_missing_physical_orphan" not in codes3
    assert "file_active_missing_bytes" not in codes3


def test_reconcile_api_requires_admin_and_defaults_to_read_only(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="REC-API")
    _upload(client, headers, project["id"])

    anonymous = client.post("/api/v1/gc/reconcile", json={})
    assert anonymous.status_code == 401
    resp = client.post("/api/v1/gc/reconcile", headers=headers, json={})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["dry_run"] is True
    assert body["scanned_db"] == 1
    assert body["issues"] == []
    runs = client.get("/api/v1/gc/runs", headers=headers)
    assert runs.status_code == 200
