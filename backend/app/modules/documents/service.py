"""Document service: upload validation, storage, metadata and audited download."""

from __future__ import annotations

import hashlib
import re
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO, cast

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, ConflictError, NotFoundError, ValidationError
from app.core.tenant_dependencies import Principal
from app.modules.audit.service import record_audit
from app.modules.documents import access
from app.modules.documents import repository as repo
from app.modules.documents.content_check import validate_upload
from app.modules.documents.models import FileObject
from app.modules.documents.schemas import FileOut
from app.modules.documents.storage import get_storage

ALLOWED_MIME_TYPES = frozenset(
    {
        "application/pdf",
        "application/zip",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "image/png",
        "image/jpeg",
        "image/webp",
        "text/plain",
        "text/csv",
    }
)

_EXT_RE = re.compile(r"^\.[a-z0-9]{1,9}$")
SNIFF_BYTES = 64 * 1024


def normalize_filename(name: str | None) -> str:
    raw = (name or "").replace("\\", "/").split("/")[-1]
    cleaned = "".join(ch for ch in raw if ch.isprintable() and ch not in '\r\n"').strip()
    if not cleaned or cleaned in (".", ".."):
        raise ValidationError("A valid file name is required", code="invalid_filename")
    return cleaned[:255]


def _extension(name: str) -> str:
    suffix = Path(name).suffix.lower()
    return suffix if _EXT_RE.match(suffix) else ""


async def upload_document(
    session: Session,
    principal: Principal,
    *,
    upload: UploadFile,
    project_id: uuid.UUID | None,
) -> FileOut:
    if project_id is not None:
        access.require_project_document_access(
            session,
            principal,
            project_id=project_id,
            permission="document.upload",
        )
    filename = normalize_filename(upload.filename)
    content_type = (upload.content_type or "application/octet-stream").split(";")[0].strip().lower()
    if content_type not in ALLOWED_MIME_TYPES:
        raise AppError(
            "Unsupported file type",
            code="unsupported_media_type",
            status_code=415,
            details={"content_type": content_type},
        )

    max_bytes = settings.upload_max_bytes
    hasher = hashlib.sha256()
    size = 0
    with tempfile.SpooledTemporaryFile(max_size=2 * 1024 * 1024) as spool:
        prefix = b""
        while chunk := await upload.read(1024 * 1024):
            size += len(chunk)
            if size > max_bytes:
                raise AppError(
                    "File exceeds the configured size limit",
                    code="file_too_large",
                    status_code=413,
                    details={"max_bytes": max_bytes},
                )
            if len(prefix) < SNIFF_BYTES:
                prefix += chunk[: SNIFF_BYTES - len(prefix)]
            hasher.update(chunk)
            spool.write(chunk)
        if size == 0:
            raise ValidationError("Empty files are not allowed", code="empty_file")
        spool.seek(0)
        validate_upload(
            filename=filename,
            declared_content_type=content_type,
            data_prefix=prefix,
            prefix_is_complete=size <= SNIFF_BYTES,
            container=cast(BinaryIO, spool),
        )
        spool.seek(0)
        key = (
            f"{principal.tenant_id}/{datetime.now(UTC):%Y/%m}/"
            f"{uuid.uuid4().hex}{_extension(filename)}"
        )
        storage = get_storage()
        written = storage.put(key, cast(BinaryIO, spool))
        if written != size:
            storage.delete(key)
            raise AppError("Upload was truncated", code="upload_incomplete", status_code=500)

    file_object = FileObject(
        tenant_id=principal.tenant_id,
        project_id=project_id,
        uploaded_by=principal.user_id,
        original_name=filename,
        stored_key=key,
        content_type=content_type,
        size_bytes=size,
        sha256=hasher.hexdigest(),
        storage_backend=storage.name,
        status="active",
    )
    repo.add_file(session, file_object)
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="document.upload",
        resource_type="file_object",
        resource_id=file_object.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={
            "name": filename,
            "size_bytes": size,
            "sha256": file_object.sha256,
            "content_type": content_type,
            "project_id": str(project_id) if project_id else None,
            "public": project_id is None,
        },
    )
    try:
        session.commit()
    except Exception:
        session.rollback()
        try:
            storage.delete(key)
        except Exception:  # pragma: no cover - orphan left for reconcile
            pass
        raise
    return FileOut.model_validate(file_object)


def get_download(
    session: Session,
    principal: Principal,
    *,
    file_id: uuid.UUID,
) -> tuple[FileObject, BinaryIO]:
    file_object = repo.get_file(session, principal.tenant_id, file_id)
    if file_object is None or file_object.status != "active":
        raise NotFoundError("File not found")
    access.require_document_access(
        session, principal, file_object=file_object, permission="document.download"
    )
    storage = get_storage()
    if not storage.exists(file_object.stored_key):
        raise AppError(
            "File content is missing from storage",
            code="file_content_missing",
            status_code=404,
        )
    stream = storage.get(file_object.stored_key)
    # The audit row is committed before streaming begins.
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="document.download",
        resource_type="file_object",
        resource_id=file_object.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={
            "name": file_object.original_name,
            "sha256": file_object.sha256,
            "project_id": str(file_object.project_id) if file_object.project_id else None,
        },
    )
    session.commit()
    return file_object, stream


def encode_cursor(file_object: FileObject) -> str:
    import base64
    import json

    payload = json.dumps(
        {"created_at": file_object.created_at.isoformat(), "id": str(file_object.id)},
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    import base64
    import json

    try:
        padding = "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(cursor + padding)
        data = json.loads(raw.decode("utf-8"))
        created_at = datetime.fromisoformat(str(data["created_at"]))
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=UTC)
        cursor_id = uuid.UUID(str(data["id"]))
    except Exception as exc:  # noqa: BLE001 - malformed client cursor
        raise ValidationError("Invalid pagination cursor", code="invalid_cursor") from exc
    return created_at, cursor_id


def list_documents(
    session: Session,
    principal: Principal,
    *,
    project_id: uuid.UUID | None,
    keyword: str | None = None,
    status_filter: str | None = None,
    content_type: str | None = None,
    scope: str = "all",
    cursor: str | None = None,
    offset: int,
    limit: int,
) -> tuple[list[FileOut], int, str | None]:
    cursor_value = decode_cursor(cursor) if cursor else None
    if project_id is not None:
        access.require_project_document_access(
            session,
            principal,
            project_id=project_id,
            permission="document.read",
        )
        rows, total = repo.list_files(
            session,
            principal.tenant_id,
            project_id=project_id,
            keyword=keyword,
            status_filter=status_filter,
            content_type=content_type,
            cursor=cursor_value,
            offset=offset,
            limit=limit + 1,
        )
    elif scope == "public":
        rows, total = repo.list_files(
            session,
            principal.tenant_id,
            accessible_project_ids=[],
            include_public=access.has_tenant_permission(principal, "document.read"),
            keyword=keyword,
            status_filter=status_filter,
            content_type=content_type,
            cursor=cursor_value,
            offset=offset,
            limit=limit + 1,
        )
    else:
        include_public = access.has_tenant_permission(principal, "document.read")
        accessible = access.accessible_project_ids(session, principal, "document.read")
        rows, total = repo.list_files(
            session,
            principal.tenant_id,
            accessible_project_ids=accessible,
            include_public=include_public,
            keyword=keyword,
            status_filter=status_filter,
            content_type=content_type,
            cursor=cursor_value,
            offset=offset,
            limit=limit + 1,
        )
    next_cursor = encode_cursor(rows[limit - 1]) if len(rows) > limit else None
    rows = rows[:limit]
    counts = repo.active_attachment_counts(
        session, principal.tenant_id, [row.id for row in rows]
    )
    return [
        FileOut.model_validate(row).model_copy(
            update={
                "reference_count": counts.get(row.id, 0),
                "status": row.status,
            }
        )
        for row in rows
    ], total, next_cursor


def delete_document(
    session: Session,
    principal: Principal,
    *,
    file_id: uuid.UUID,
) -> None:
    file_object = repo.get_file_for_update(session, principal.tenant_id, file_id)
    if file_object is None or file_object.deleted_at is not None:
        raise NotFoundError("File not found")
    access.require_document_access(
        session, principal, file_object=file_object, permission="document.delete"
    )
    # Re-check active references under the file row lock: attachment creation
    # takes the same lock first, so no link can appear between check and update.
    references = repo.active_attachment_count(session, principal.tenant_id, file_id)
    if references > 0:
        record_audit(
            session,
            tenant_id=principal.tenant_id,
            action="document.delete",
            resource_type="file_object",
            resource_id=file_object.id,
            actor_user_id=principal.user_id,
            actor_membership_id=principal.membership_id,
            result="denied",
            reason="file has active evidence references",
            metadata={"reference_count": references},
        )
        session.commit()
        raise ConflictError(
            "File is still referenced by evidence attachments",
            code="file_in_use",
            details={"reference_count": references},
        )
    file_object.deleted_at = datetime.now(UTC)
    file_object.deleted_by = principal.user_id
    file_object.deleted_reason = "user_delete"
    file_object.status = "deleted"
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="document.delete",
        resource_type="file_object",
        resource_id=file_object.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={
            "name": file_object.original_name,
            "project_id": str(file_object.project_id) if file_object.project_id else None,
            # Business deletion never removes the physical object; reclamation
            # goes through the audited GC lifecycle.
            "physical_reclaim": "deferred_to_gc",
        },
    )
    session.commit()
