"""Evidence attachment service.

Links already-stored ``file_objects`` blobs to business objects. The binary
lives in the document store; this module only persists and authorises the
metadata link, enforcing tenant + project + object scope.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.modules.attachments.schemas import AttachmentCreate, AttachmentOut
from app.modules.audit.service import record_audit
from app.modules.commissioning.models import Acceptance, CommissioningItem, CommissioningTask
from app.modules.documents.models import EntityAttachment, FileObject
from app.modules.equipment.models import ConstructionRecord
from app.modules.issues.models import IssueRectification, IssueReinspection, ProjectIssue
from app.modules.project.models import Project
from app.modules.tasks.models import ProjectTask

_ENTITY_MODELS: dict[str, Any] = {
    "project": Project,
    "construction_task": ProjectTask,
    "construction_record": ConstructionRecord,
    "quality_issue": ProjectIssue,
    "issue_rectification": IssueRectification,
    "issue_reinspection": IssueReinspection,
    "commissioning_task": CommissioningTask,
    "commissioning_item": CommissioningItem,
    "acceptance": Acceptance,
}


def _attachment_out(row: EntityAttachment, file_object: FileObject) -> AttachmentOut:
    return AttachmentOut(
        id=row.id,
        tenant_id=row.tenant_id,
        project_id=row.project_id,
        entity_type=row.entity_type,
        entity_id=row.entity_id,
        file_id=row.file_id,
        evidence_kind=row.evidence_kind,
        note=row.note,
        uploaded_by_user_id=row.uploaded_by_user_id,
        created_at=row.created_at,
        file_name=file_object.original_name,
        content_type=file_object.content_type,
        size_bytes=file_object.size_bytes,
        file_status=file_object.status if file_object.deleted_at is None else "deleted",
        file_accessible=file_object.deleted_at is None and file_object.status == "active",
    )


def _ensure_project(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> Project:
    project = session.execute(
        select(Project).where(
            Project.tenant_id == tenant_id,
            Project.id == project_id,
            Project.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if project is None:
        raise NotFoundError("Project not found")
    return project


def _ensure_entity(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
) -> None:
    model = _ENTITY_MODELS.get(entity_type)
    if model is None:
        raise ValidationError(
            f"Unsupported entity type: {entity_type}", code="unsupported_entity_type"
        )
    if entity_type == "project":
        found = session.execute(
            select(Project.id).where(
                Project.tenant_id == tenant_id,
                Project.id == entity_id,
                Project.id == project_id,
                Project.deleted_at.is_(None),
            )
        ).scalar_one_or_none()
    else:
        found = session.execute(
            select(model.id).where(
                model.tenant_id == tenant_id,
                model.project_id == project_id,
                model.id == entity_id,
            )
        ).scalar_one_or_none()
    if found is None:
        raise ValidationError(
            "Business object not found in this project/tenant",
            code="entity_not_found",
            details={"entity_type": entity_type, "entity_id": str(entity_id)},
        )


def _ensure_entity_open_for_evidence(
    session: Session,
    tenant_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
) -> None:
    if entity_type != "quality_issue":
        return
    status = session.execute(
        select(ProjectIssue.status).where(
            ProjectIssue.tenant_id == tenant_id,
            ProjectIssue.id == entity_id,
        )
    ).scalar_one_or_none()
    if status == "closed":
        raise ConflictError(
            "Cannot attach new evidence to a closed issue",
            code="issue_closed_immutable",
        )


def create_attachment(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: AttachmentCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> AttachmentOut:
    _ensure_project(session, tenant_id, project_id)
    _ensure_entity(
        session, tenant_id, project_id, payload.entity_type, payload.entity_id
    )
    _ensure_entity_open_for_evidence(
        session, tenant_id, payload.entity_type, payload.entity_id
    )
    # Lock the file row first (same lock order as document deletion):
    # serialises attachment creation against delete/GC so a link can never be
    # attached to a file that is simultaneously being deleted.
    file_object = session.execute(
        select(FileObject)
        .where(
            FileObject.tenant_id == tenant_id,
            FileObject.id == payload.file_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if file_object is None or file_object.deleted_at is not None:
        raise ValidationError("File not found in this tenant", code="file_not_found")
    if file_object.project_id is None or file_object.project_id != project_id:
        raise ValidationError(
            "File belongs to a different project",
            code="file_project_mismatch",
        )
    duplicate = session.execute(
        select(EntityAttachment.id).where(
            EntityAttachment.tenant_id == tenant_id,
            EntityAttachment.entity_type == payload.entity_type,
            EntityAttachment.entity_id == payload.entity_id,
            EntityAttachment.file_id == payload.file_id,
            EntityAttachment.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if duplicate is not None:
        raise ConflictError(
            "This file is already attached to the object", code="attachment_exists"
        )
    row = EntityAttachment(
        tenant_id=tenant_id,
        project_id=project_id,
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        file_id=payload.file_id,
        evidence_kind=payload.evidence_kind,
        note=payload.note,
        uploaded_by_user_id=actor_user_id,
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            "Attachment violates a database integrity constraint",
            code="attachment_conflict",
        ) from exc
    record_audit(
        session,
        tenant_id=tenant_id,
        action="evidence.attach",
        resource_type="entity_attachment",
        resource_id=row.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "entity_type": payload.entity_type,
            "entity_id": str(payload.entity_id),
            "file_id": str(payload.file_id),
            "evidence_kind": payload.evidence_kind,
        },
    )
    out = _attachment_out(row, file_object)
    session.commit()
    return out


def list_attachments(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
) -> list[AttachmentOut]:
    _ensure_project(session, tenant_id, project_id)
    filters = [
        EntityAttachment.tenant_id == tenant_id,
        EntityAttachment.project_id == project_id,
        EntityAttachment.deleted_at.is_(None),
    ]
    if entity_type:
        filters.append(EntityAttachment.entity_type == entity_type)
    if entity_id is not None:
        filters.append(EntityAttachment.entity_id == entity_id)
    rows = session.execute(
        select(EntityAttachment, FileObject)
        .join(
            FileObject,
            (FileObject.id == EntityAttachment.file_id)
            & (FileObject.tenant_id == EntityAttachment.tenant_id),
        )
        .where(*filters)
        .order_by(EntityAttachment.created_at.desc())
    ).all()
    return [_attachment_out(row, file_object) for row, file_object in rows]


def delete_attachment(
    session: Session,
    tenant_id: uuid.UUID,
    attachment_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> None:
    row = session.execute(
        select(EntityAttachment)
        .where(
            EntityAttachment.tenant_id == tenant_id,
            EntityAttachment.id == attachment_id,
            EntityAttachment.deleted_at.is_(None),
        )
        .with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Attachment not found")
    row.deleted_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="evidence.detach",
        resource_type="entity_attachment",
        resource_id=row.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "entity_type": row.entity_type,
            "entity_id": str(row.entity_id),
            "file_id": str(row.file_id),
        },
    )
    session.commit()
