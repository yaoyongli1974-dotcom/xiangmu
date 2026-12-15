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
from app.core.errors import AppError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.documents import repository as repo
from app.modules.documents.models import FileObject
from app.modules.documents.schemas import FileOut
from app.modules.documents.storage import get_storage
from app.modules.project import repository as project_repo

ALLOWED_MIME_TYPES = {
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

_EXT_RE = re.compile(r"^\.[a-z0-9]{1,9}$")


def normalize_filename(name: str | None) -> str:
    raw = (name or "").replace("\\", "/").split("/")[-1]
    cleaned = "".join(ch for ch in raw if ch.isprintable() and ch not in '\r\n"').strip()
    if not cleaned:
        raise ValidationError("A valid file name is required", code="invalid_filename")
    return cleaned[:255]


def _extension(name: str) -> str:
    suffix = Path(name).suffix.lower()
    return suffix if _EXT_RE.match(suffix) else ""


async def upload_document(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    uploader_user_id: uuid.UUID,
    uploader_membership_id: uuid.UUID,
    upload: UploadFile,
    project_id: uuid.UUID | None,
) -> FileOut:
    filename = normalize_filename(upload.filename)
    content_type = (upload.content_type or "application/octet-stream").split(";")[0].strip().lower()
    if content_type not in ALLOWED_MIME_TYPES:
        raise AppError(
            "Unsupported file type",
            code="unsupported_media_type",
            status_code=415,
            details={"content_type": content_type},
        )
    if project_id is not None:
        if project_repo.get_project(session, tenant_id, project_id) is None:
            raise NotFoundError("Project not found")

    max_bytes = settings.upload_max_bytes
    hasher = hashlib.sha256()
    size = 0
    with tempfile.SpooledTemporaryFile(max_size=2 * 1024 * 1024) as spool:
        while chunk := await upload.read(1024 * 1024):
            size += len(chunk)
            if size > max_bytes:
                raise AppError(
                    "File exceeds the configured size limit",
                    code="file_too_large",
                    status_code=413,
                    details={"max_bytes": max_bytes},
                )
            hasher.update(chunk)
            spool.write(chunk)
        if size == 0:
            raise ValidationError("Empty files are not allowed", code="empty_file")
        spool.seek(0)
        key = f"{tenant_id}/{datetime.now(UTC):%Y/%m}/{uuid.uuid4().hex}{_extension(filename)}"
        storage = get_storage()
        try:
            written = storage.put(key, cast(BinaryIO, spool))
        except Exception:
            storage.delete(key)
            raise
        if written != size:
            storage.delete(key)
            raise AppError("Upload was truncated", code="upload_incomplete", status_code=500)

    file_object = FileObject(
        tenant_id=tenant_id,
        project_id=project_id,
        uploaded_by=uploader_user_id,
        original_name=filename,
        stored_key=key,
        content_type=content_type,
        size_bytes=size,
        sha256=hasher.hexdigest(),
        storage_backend=storage.name,
    )
    repo.add_file(session, file_object)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="document.upload",
        resource_type="file_object",
        resource_id=file_object.id,
        actor_user_id=uploader_user_id,
        actor_membership_id=uploader_membership_id,
        metadata={
            "name": filename,
            "size_bytes": size,
            "sha256": file_object.sha256,
            "content_type": content_type,
        },
    )
    try:
        session.commit()
    except Exception:
        session.rollback()
        storage.delete(key)
        raise
    return FileOut.model_validate(file_object)


def get_download(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    file_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> tuple[FileObject, BinaryIO]:
    file_object = repo.get_file(session, tenant_id, file_id)
    if file_object is None:
        raise NotFoundError("File not found")
    storage = get_storage()
    if not storage.exists(file_object.stored_key):
        raise NotFoundError("File content is missing from storage")
    stream = storage.get(file_object.stored_key)
    # The audit row is committed before streaming begins.
    record_audit(
        session,
        tenant_id=tenant_id,
        action="document.download",
        resource_type="file_object",
        resource_id=file_object.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"name": file_object.original_name, "sha256": file_object.sha256},
    )
    session.commit()
    return file_object, stream


def list_documents(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    project_id: uuid.UUID | None,
    offset: int,
    limit: int,
) -> tuple[list[FileOut], int]:
    rows, total = repo.list_files(
        session, tenant_id, project_id=project_id, offset=offset, limit=limit
    )
    return [FileOut.model_validate(row) for row in rows], total


def delete_document(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    file_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> None:
    file_object = repo.get_file(session, tenant_id, file_id)
    if file_object is None:
        raise NotFoundError("File not found")
    file_object.deleted_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="document.delete",
        resource_type="file_object",
        resource_id=file_object.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "name": file_object.original_name,
            # v0.5.0: business deletion never removes the physical object;
            # reclamation goes through the audited GC lifecycle.
            "physical_reclaim": "deferred_to_gc",
        },
    )
    session.commit()
