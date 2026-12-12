"""File object repository."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.documents.models import FileObject


def add_file(session: Session, file_object: FileObject) -> FileObject:
    session.add(file_object)
    session.flush()
    return file_object


def get_file(
    session: Session, tenant_id: uuid.UUID, file_id: uuid.UUID
) -> FileObject | None:
    return session.execute(
        select(FileObject).where(
            FileObject.id == file_id,
            FileObject.tenant_id == tenant_id,
            FileObject.deleted_at.is_(None),
        )
    ).scalar_one_or_none()


def list_files(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    project_id: uuid.UUID | None = None,
    offset: int = 0,
    limit: int = 20,
) -> tuple[list[FileObject], int]:
    conditions = [FileObject.tenant_id == tenant_id, FileObject.deleted_at.is_(None)]
    if project_id is not None:
        conditions.append(FileObject.project_id == project_id)
    total = session.execute(
        select(func.count()).select_from(FileObject).where(*conditions)
    ).scalar_one()
    rows = list(
        session.execute(
            select(FileObject)
            .where(*conditions)
            .order_by(FileObject.created_at.desc())
            .offset(offset)
            .limit(limit)
        ).scalars()
    )
    return rows, total
