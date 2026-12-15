"""File GC lifecycle service.

Safety-first physical reclamation:

* candidate discovery uses database facts only (soft-deleted FileObject, no
  active attachment link, grace period elapsed, storage backend/key valid);
* execution requires an explicit caller, a lease and a re-check immediately
  before deleting the storage object;
* failures are classified; transient errors back off with jitter, permanent
  errors stop retrying; repeated deletion is idempotent.
"""

from __future__ import annotations

import random
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.documents.models import EntityAttachment, FileObject
from app.modules.documents.storage import get_storage
from app.modules.gc.models import FileGcJob

DEFAULT_GRACE_DAYS = 7
LEASE_SECONDS = 300
MAX_ATTEMPTS = 5
ACTIVE_STATUSES = ("leased", "deleting")


class GcError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _bind_tenant(session: Session, tenant_id: uuid.UUID) -> None:
    """Ensure the RLS tenant context is set for the current transaction.

    Service functions commit inside the call, which clears a transaction-local
    ``app.tenant_id``; re-binding at entry keeps direct callers (CLI/tests) safe.
    """
    session.execute(
        text("SELECT set_config('app.tenant_id', :tenant, true)"),
        {"tenant": str(tenant_id)},
    )


def _active_link_exists(session: Session, tenant_id: uuid.UUID, file_id: uuid.UUID) -> bool:
    return (
        session.execute(
            select(EntityAttachment.id)
            .where(
                EntityAttachment.tenant_id == tenant_id,
                EntityAttachment.file_id == file_id,
                EntityAttachment.deleted_at.is_(None),
            )
            .limit(1)
        ).scalar_one_or_none()
        is not None
    )


def discover_candidates(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    grace_days: int = DEFAULT_GRACE_DAYS,
    project_id: uuid.UUID | None = None,
    actor_user_id: uuid.UUID | None = None,
    actor_membership_id: uuid.UUID | None = None,
) -> dict[str, object]:
    """Create/refresh candidate jobs. Never deletes anything."""
    _bind_tenant(session, tenant_id)
    if grace_days < 0:
        raise ValidationError("grace_days must be non-negative", code="invalid_grace")
    cutoff = datetime.now(UTC) - timedelta(days=grace_days)
    filters = [
        FileObject.tenant_id == tenant_id,
        FileObject.deleted_at.is_not(None),
        FileObject.deleted_at <= cutoff,
    ]
    if project_id is not None:
        filters.append(FileObject.project_id == project_id)
    files = session.execute(select(FileObject).where(*filters)).scalars().all()

    created = 0
    skipped_active = 0
    skipped_existing = 0
    for file_object in files:
        if _active_link_exists(session, tenant_id, file_object.id):
            skipped_active += 1
            continue
        existing = session.execute(
            select(FileGcJob).where(
                FileGcJob.tenant_id == tenant_id,
                FileGcJob.file_object_id == file_object.id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            if existing.status in ("deleted", "cancelled", "failed_terminal"):
                skipped_existing += 1
                continue
            skipped_existing += 1
            continue
        eligible_at = file_object.deleted_at or datetime.now(UTC)
        session.add(
            FileGcJob(
                tenant_id=tenant_id,
                file_object_id=file_object.id,
                project_id=file_object.project_id,
                candidate_reason="soft_deleted_no_active_reference",
                eligible_at=eligible_at,
                status="candidate",
                attempt_count=0,
            )
        )
        created += 1
    record_audit(
        session,
        tenant_id=tenant_id,
        action="gc.scan",
        resource_type="file_gc",
        resource_id=None,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"created": created, "skipped_active": skipped_active},
    )
    session.commit()
    return {
        "scanned": len(files),
        "created": created,
        "skipped_active_reference": skipped_active,
        "skipped_existing": skipped_existing,
    }


def report(session: Session, tenant_id: uuid.UUID) -> dict[str, object]:
    _bind_tenant(session, tenant_id)
    rows = session.execute(
        select(FileGcJob.status, func.count())
        .where(FileGcJob.tenant_id == tenant_id)
        .group_by(FileGcJob.status)
    ).all()
    return {status: int(count) for status, count in rows}


def dry_run(session: Session, tenant_id: uuid.UUID, *, limit: int = 100) -> list[dict[str, object]]:
    _bind_tenant(session, tenant_id)
    rows = (
        session.execute(
            select(FileGcJob)
            .where(FileGcJob.tenant_id == tenant_id, FileGcJob.status.in_(["candidate", "pending"]))
            .order_by(FileGcJob.eligible_at)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    result: list[dict[str, object]] = []
    for job in rows:
        file_object = session.get(FileObject, job.file_object_id)
        result.append(
            {
                "job_id": str(job.id),
                "file_object_id": str(job.file_object_id),
                "status": job.status,
                "eligible_at": job.eligible_at.isoformat(),
                "stored_key": file_object.stored_key if file_object else None,
                "would_delete": file_object is not None
                and file_object.deleted_at is not None
                and not _active_link_exists(session, tenant_id, job.file_object_id),
            }
        )
    return result


def enqueue(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    limit: int = 100,
    actor_user_id: uuid.UUID | None = None,
    actor_membership_id: uuid.UUID | None = None,
) -> int:
    _bind_tenant(session, tenant_id)
    rows = (
        session.execute(
            select(FileGcJob)
            .where(FileGcJob.tenant_id == tenant_id, FileGcJob.status == "candidate")
            .order_by(FileGcJob.eligible_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        .scalars()
        .all()
    )
    for job in rows:
        job.status = "pending"
        job.next_retry_at = None
    record_audit(
        session,
        tenant_id=tenant_id,
        action="gc.enqueue",
        resource_type="file_gc",
        resource_id=None,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"count": len(rows)},
    )
    session.commit()
    return len(rows)


def claim(
    session: Session, tenant_id: uuid.UUID, *, worker: str, limit: int = 10
) -> list[FileGcJob]:
    _bind_tenant(session, tenant_id)
    now = datetime.now(UTC)
    # Recover expired leases first (worker crash safety).
    expired = (
        session.execute(
            select(FileGcJob)
            .where(
                FileGcJob.tenant_id == tenant_id,
                FileGcJob.status.in_(ACTIVE_STATUSES),
                FileGcJob.lease_expires_at.is_not(None),
                FileGcJob.lease_expires_at < now,
            )
            .with_for_update(skip_locked=True)
        )
        .scalars()
        .all()
    )
    for job in expired:
        job.status = "failed_retryable"
        job.lease_owner = None
        job.lease_expires_at = None
        job.last_error_code = "lease_expired"
        job.last_error_summary = "Worker lease expired before completion"
        job.next_retry_at = now

    rows = list(
        session.execute(
            select(FileGcJob)
            .where(
                FileGcJob.tenant_id == tenant_id,
                FileGcJob.status.in_(["pending", "failed_retryable"]),
                (FileGcJob.next_retry_at.is_(None)) | (FileGcJob.next_retry_at <= now),
            )
            .order_by(FileGcJob.eligible_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        .scalars()
        .all()
    )
    session.flush()
    for job in rows:
        job.status = "leased"
        job.lease_owner = worker
        job.lease_expires_at = now + timedelta(seconds=LEASE_SECONDS)
    session.commit()
    return list(rows)


def _recheck_eligible(session: Session, job: FileGcJob, file_object: FileObject) -> None:
    if file_object.deleted_at is None:
        raise GcError("gc_not_eligible", "File object is not soft-deleted")
    if file_object.stored_key.split("/", 1)[0] != str(job.tenant_id):
        raise GcError("gc_invalid_path", "Storage key does not belong to the tenant")
    if file_object.storage_backend != "local":
        raise GcError("gc_unsupported_backend", "Only the local backend is supported")
    if _active_link_exists(session, job.tenant_id, file_object.id):
        raise GcError("gc_not_eligible", "File still has an active attachment")


def _classify(exc: Exception) -> tuple[str, str, bool]:
    """Return (code, summary, retryable)."""
    if isinstance(exc, GcError):
        return exc.code, exc.message, False
    if isinstance(exc, FileNotFoundError):
        return "gc_object_missing", "Storage object already missing", False
    if isinstance(exc, ValidationError):
        return "gc_invalid_path", "Storage path failed validation", False
    if isinstance(exc, PermissionError):
        return "gc_permission_denied", "Storage permission denied", False
    if isinstance(exc, OSError):
        return "gc_transient_io", "Transient storage I/O error", True
    return "gc_unknown", "Unclassified storage error", False


def execute(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    worker: str,
    limit: int = 10,
    actor_user_id: uuid.UUID | None = None,
    actor_membership_id: uuid.UUID | None = None,
) -> dict[str, object]:
    jobs = claim(session, tenant_id, worker=worker, limit=limit)
    _bind_tenant(session, tenant_id)
    storage = get_storage()
    deleted = 0
    failed = 0
    results: list[dict[str, object]] = []
    for job in jobs:
        file_object = session.get(FileObject, job.file_object_id)
        if file_object is None:
            job.status = "failed_terminal"
            job.last_error_code = "gc_file_row_missing"
            job.last_error_summary = "File object row disappeared"
            job.completed_at = datetime.now(UTC)
            failed += 1
            results.append({"job_id": str(job.id), "result": "failed_terminal"})
            continue
        job.status = "deleting"
        job.attempt_count += 1
        try:
            _recheck_eligible(session, job, file_object)
            storage.delete(file_object.stored_key)
            job.status = "deleted"
            job.completed_at = datetime.now(UTC)
            job.lease_owner = None
            job.lease_expires_at = None
            job.last_error_code = None
            job.last_error_summary = None
            deleted += 1
            results.append({"job_id": str(job.id), "result": "deleted"})
        except Exception as exc:  # classify and continue with the batch
            code, summary, retryable = _classify(exc)
            job.lease_owner = None
            job.lease_expires_at = None
            job.last_error_code = code
            job.last_error_summary = summary[:500]
            if code == "gc_object_missing" and not _active_link_exists(
                session, job.tenant_id, job.file_object_id
            ):
                # Idempotent: the object is already gone.
                job.status = "deleted"
                job.completed_at = datetime.now(UTC)
                deleted += 1
                results.append({"job_id": str(job.id), "result": "deleted"})
                continue
            if retryable and job.attempt_count < MAX_ATTEMPTS:
                job.status = "failed_retryable"
                backoff = min(3600, 2**job.attempt_count * 30)
                job.next_retry_at = datetime.now(UTC) + timedelta(
                    seconds=backoff + random.randint(0, 15)
                )
            else:
                job.status = "failed_terminal"
                job.completed_at = datetime.now(UTC)
            failed += 1
            results.append({"job_id": str(job.id), "result": job.status, "error": code})
        record_audit(
            session,
            tenant_id=tenant_id,
            action="gc.execute",
            resource_type="file_gc_job",
            resource_id=job.id,
            actor_user_id=actor_user_id,
            actor_membership_id=actor_membership_id,
            metadata={
                "file_object_id": str(job.file_object_id),
                "result": job.status,
                "attempt": job.attempt_count,
            },
        )
    session.commit()
    return {"claimed": len(jobs), "deleted": deleted, "failed": failed, "results": results}


def cancel(
    session: Session,
    tenant_id: uuid.UUID,
    job_id: uuid.UUID,
    *,
    reason: str,
    actor_user_id: uuid.UUID | None = None,
    actor_membership_id: uuid.UUID | None = None,
) -> dict[str, object]:
    _bind_tenant(session, tenant_id)
    job = session.execute(
        select(FileGcJob)
        .where(FileGcJob.tenant_id == tenant_id, FileGcJob.id == job_id)
        .with_for_update()
    ).scalar_one_or_none()
    if job is None:
        raise NotFoundError("GC job not found")
    if job.status in ("deleted", "deleting"):
        raise ConflictError("Cannot cancel a completed GC job", code="gc_cancel_conflict")
    job.status = "cancelled"
    job.lease_owner = None
    job.lease_expires_at = None
    job.completed_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="gc.cancel",
        resource_type="file_gc_job",
        resource_id=job.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        reason=reason,
        metadata={"file_object_id": str(job.file_object_id)},
    )
    session.commit()
    return {"job_id": str(job.id), "status": job.status}
