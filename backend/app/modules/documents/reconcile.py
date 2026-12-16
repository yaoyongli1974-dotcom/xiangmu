"""Database ↔ storage reconciliation and orphan recovery (v0.8.0).

Default mode is **read-only** and produces a structured report. Repair is an
explicit opt-in (``repair=True``) and only performs safe, audited actions:

* ``file_active_missing_bytes`` → mark ``failed`` (downloads refuse anyway);
* ``file_deleted_bytes_present`` → never deleted here; left to GC;
* ``db_missing_physical_orphan`` → reported only by default; with repair,
  storage objects with no DB row are removed **only** when ``allow_orphan_delete``
  is set and the key belongs to the scanned tenant prefix;
* ``sha256_mismatch`` → mark ``failed`` (never silently served);
* ``attachment_on_deleted_file`` → high-priority report; no automatic change;
* stale ``.tmp`` part files → removed with repair.

The scanner is batched, idempotent and logs every action to the audit trail.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.errors import ValidationError
from app.modules.audit.service import record_audit
from app.modules.documents.models import EntityAttachment, FileObject
from app.modules.documents.storage import LocalStorage, get_storage

ISSUE_FILE_ACTIVE_MISSING = "file_active_missing_bytes"
ISSUE_FILE_DELETED_PRESENT = "file_deleted_bytes_present"
ISSUE_ORPHAN_OBJECT = "db_missing_physical_orphan"
ISSUE_SHA_MISMATCH = "sha256_mismatch"
ISSUE_ATTACHMENT_ON_DELETED = "attachment_on_deleted_file"
ISSUE_PENDING_FILE = "file_pending_uncommitted"
ISSUE_STALE_TMP = "stale_tmp_part"
ISSUE_BACKEND_UNSUPPORTED = "storage_backend_unsupported"


@dataclass
class ReconcileReport:
    tenant_id: str
    dry_run: bool
    scanned_db: int = 0
    scanned_storage: int = 0
    issues: list[dict[str, object]] = field(default_factory=list)
    repaired: list[dict[str, object]] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    started_at: str = ""
    duration_ms: int = 0

    def to_dict(self) -> dict[str, object]:
        return {
            "tenant_id": self.tenant_id,
            "dry_run": self.dry_run,
            "scanned_db": self.scanned_db,
            "scanned_storage": self.scanned_storage,
            "counts": self.counts,
            "issues": self.issues,
            "repaired": self.repaired,
            "started_at": self.started_at,
            "duration_ms": self.duration_ms,
        }


def _bind(session: Session, tenant_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT set_config('app.tenant_id', :tenant, true)"),
        {"tenant": str(tenant_id)},
    )


def reconcile_storage(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    repair: bool = False,
    allow_orphan_delete: bool = False,
    batch_size: int = 200,
    stale_tmp_seconds: float | None = 3600.0,
    actor_user_id: uuid.UUID | None = None,
    actor_membership_id: uuid.UUID | None = None,
    storage: LocalStorage | None = None,
) -> ReconcileReport:
    if batch_size < 1 or batch_size > 1000:
        raise ValidationError("batch_size must be between 1 and 1000", code="invalid_batch")
    started = datetime.now(UTC)
    report = ReconcileReport(
        tenant_id=str(tenant_id),
        dry_run=not repair,
        started_at=started.isoformat(),
    )
    _bind(session, tenant_id)
    backend = storage or get_storage()
    tenant_prefix = str(tenant_id) + "/"

    def issue(code: str, **details: object) -> None:
        report.counts[code] = report.counts.get(code, 0) + 1
        report.issues.append({"code": code, **details})

    known_keys: set[str] = set()
    offset = 0
    while True:
        rows = (
            session.execute(
                select(FileObject)
                .where(FileObject.tenant_id == tenant_id)
                .order_by(FileObject.id)
                .offset(offset)
                .limit(batch_size)
            )
            .scalars()
            .all()
        )
        if not rows:
            break
        offset += len(rows)
        report.scanned_db += len(rows)
        for file_object in rows:
            known_keys.add(file_object.stored_key)
            details = {
                "file_id": str(file_object.id),
                "stored_key": file_object.stored_key,
            }
            if file_object.storage_backend != backend.name:
                issue(ISSUE_BACKEND_UNSUPPORTED, **details)
                continue
            if file_object.status == "pending":
                issue(ISSUE_PENDING_FILE, **details)
            exists = backend.exists(file_object.stored_key)
            if file_object.deleted_at is None and file_object.status == "active":
                if not exists:
                    issue(ISSUE_FILE_ACTIVE_MISSING, **details)
                    if repair:
                        file_object.status = "failed"
                        report.repaired.append({"code": ISSUE_FILE_ACTIVE_MISSING, **details})
                    continue
                if exists:
                    try:
                        size, digest = backend.hash_file(file_object.stored_key)
                    except OSError:
                        issue(ISSUE_FILE_ACTIVE_MISSING, **details)
                        continue
                    if size != file_object.size_bytes or digest != file_object.sha256:
                        issue(ISSUE_SHA_MISMATCH, **details)
                        if repair:
                            file_object.status = "failed"
                            report.repaired.append({"code": ISSUE_SHA_MISMATCH, **details})
            if file_object.deleted_at is not None:
                if exists:
                    issue(ISSUE_FILE_DELETED_PRESENT, **details)
                active_link = session.execute(
                    select(EntityAttachment.id)
                    .where(
                        EntityAttachment.tenant_id == tenant_id,
                        EntityAttachment.file_id == file_object.id,
                        EntityAttachment.deleted_at.is_(None),
                    )
                    .limit(1)
                ).scalar_one_or_none()
                if active_link is not None:
                    issue(ISSUE_ATTACHMENT_ON_DELETED, **details)

    # Storage-side scan for this tenant's prefix only.
    for key in backend.list_keys():
        report.scanned_storage += 1
        if not key.startswith(tenant_prefix):
            continue
        if key in known_keys:
            continue
        issue(ISSUE_ORPHAN_OBJECT, stored_key=key)
        if repair and allow_orphan_delete:
            try:
                backend.delete(key)
                report.repaired.append({"code": ISSUE_ORPHAN_OBJECT, "stored_key": key})
            except Exception as exc:  # pragma: no cover - operational failure
                report.issues.append(
                    {"code": "orphan_delete_failed", "stored_key": key, "error": str(exc)[:200]}
                )

    stale_tmp = _find_stale_tmp(backend, stale_tmp_seconds)
    for path in stale_tmp:
        issue(ISSUE_STALE_TMP, path=path)
    if repair and stale_tmp:
        removed = backend.cleanup_tmp(older_than_seconds=stale_tmp_seconds)
        report.repaired.append({"code": ISSUE_STALE_TMP, "removed": removed})

    elapsed_ms = int((datetime.now(UTC) - started).total_seconds() * 1000)
    report.duration_ms = elapsed_ms
    record_audit(
        session,
        tenant_id=tenant_id,
        action="storage.reconcile",
        resource_type="file_object",
        resource_id=None,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "dry_run": not repair,
            "scanned_db": report.scanned_db,
            "scanned_storage": report.scanned_storage,
            "counts": report.counts,
            "repaired_count": len(report.repaired),
            "duration_ms": elapsed_ms,
        },
    )
    session.commit()
    return report


def _find_stale_tmp(backend: LocalStorage, older_than_seconds: float | None) -> list[str]:
    import time

    if not backend.tmp.exists():
        return []
    now = time.time()
    stale: list[str] = []
    for entry in backend.tmp.iterdir():
        try:
            if not entry.is_file():
                continue
            if older_than_seconds is None or now - entry.stat().st_mtime >= older_than_seconds:
                stale.append(entry.name)
        except OSError:
            continue
    return stale
