"""File object repository."""

from __future__ import annotations

import uuid

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session

from app.modules.documents.models import EntityAttachment, FileObject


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


def get_file_for_update(
    session: Session, tenant_id: uuid.UUID, file_id: uuid.UUID
) -> FileObject | None:
    """Lock the file row (FOR UPDATE) for lifecycle-critical transitions.

    Deletion and attachment creation both take this lock first so the two
    operations are serialised; lock order is always FileObject -> attachment.
    """
    return session.execute(
        select(FileObject)
        .where(
            FileObject.id == file_id,
            FileObject.tenant_id == tenant_id,
        )
        .with_for_update()
    ).scalar_one_or_none()


def active_attachment_count(session: Session, tenant_id: uuid.UUID, file_id: uuid.UUID) -> int:
    return session.execute(
        select(func.count())
        .select_from(EntityAttachment)
        .where(
            EntityAttachment.tenant_id == tenant_id,
            EntityAttachment.file_id == file_id,
            EntityAttachment.deleted_at.is_(None),
        )
    ).scalar_one()


def active_attachment_counts(
    session: Session, tenant_id: uuid.UUID, file_ids: list[uuid.UUID]
) -> dict[uuid.UUID, int]:
    if not file_ids:
        return {}
    rows = session.execute(
        select(EntityAttachment.file_id, func.count())
        .where(
            EntityAttachment.tenant_id == tenant_id,
            EntityAttachment.file_id.in_(file_ids),
            EntityAttachment.deleted_at.is_(None),
        )
        .group_by(EntityAttachment.file_id)
    ).all()
    return {row[0]: int(row[1]) for row in rows}


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_files(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    project_id: uuid.UUID | None = None,
    accessible_project_ids: list[uuid.UUID] | None = None,
    include_public: bool = True,
    keyword: str | None = None,
    status_filter: str | None = None,
    content_type: str | None = None,
    cursor: tuple[object, uuid.UUID] | None = None,
    offset: int = 0,
    limit: int = 20,
) -> tuple[list[FileObject], int]:
    """List active files within the caller's authorised scope.

    ``accessible_project_ids is None`` means "all projects in the tenant"
    (tenant admin); a list restricts project files to those projects.
    Filtering, stable ordering (``created_at DESC, id DESC``) and cursor
    pagination are all executed server-side.
    """
    conditions = [FileObject.tenant_id == tenant_id, FileObject.deleted_at.is_(None)]
    if project_id is not None:
        conditions.append(FileObject.project_id == project_id)
    else:
        scope_clauses = []
        if accessible_project_ids is None:
            scope_clauses.append(FileObject.project_id.is_not(None))
        elif accessible_project_ids:
            scope_clauses.append(FileObject.project_id.in_(accessible_project_ids))
        if include_public:
            scope_clauses.append(FileObject.project_id.is_(None))
        if not scope_clauses:
            return [], 0
        conditions.append(or_(*scope_clauses))
    term = (keyword or "").strip()
    if term:
        conditions.append(
            FileObject.original_name.ilike(f"%{_escape_like(term)}%", escape="\\")
        )
    if status_filter:
        conditions.append(FileObject.status == status_filter)
    if content_type:
        conditions.append(FileObject.content_type == content_type)
    total = session.execute(
        select(func.count()).select_from(FileObject).where(*conditions)
    ).scalar_one()
    page_conditions = list(conditions)
    if cursor is not None:
        cursor_created_at, cursor_id = cursor
        page_conditions.append(
            or_(
                FileObject.created_at < cursor_created_at,
                and_(
                    FileObject.created_at == cursor_created_at,
                    FileObject.id < cursor_id,
                ),
            )
        )
    stmt: Select[tuple[FileObject]] = (
        select(FileObject)
        .where(*page_conditions)
        .order_by(FileObject.created_at.desc(), FileObject.id.desc())
        .limit(limit)
    )
    if cursor is None:
        stmt = stmt.offset(offset)
    rows = list(session.execute(stmt).scalars())
    return rows, total
