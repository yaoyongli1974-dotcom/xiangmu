"""Evidence attachment HTTP endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.core.tenant_dependencies import (
    TenantAccess,
    project_access,
    project_access_by_row,
    row_project_id,
)
from app.modules.attachments import service
from app.modules.attachments.schemas import AttachmentCreate, AttachmentOut
from app.modules.documents.models import EntityAttachment

router = APIRouter(tags=["attachments"])


@router.post(
    "/projects/{project_id}/attachments",
    response_model=AttachmentOut,
    status_code=status.HTTP_201_CREATED,
)
def create_attachment(
    project_id: uuid.UUID,
    payload: AttachmentCreate,
    access: TenantAccess = Depends(project_access("evidence.manage")),
) -> AttachmentOut:
    return service.create_attachment(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/projects/{project_id}/attachments", response_model=list[AttachmentOut])
def list_attachments(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("evidence.read")),
    entity_type: str | None = Query(default=None),
    entity_id: uuid.UUID | None = Query(default=None),
) -> list[AttachmentOut]:
    return service.list_attachments(
        access.session,
        access.principal.tenant_id,
        project_id,
        entity_type=entity_type,
        entity_id=entity_id,
    )


@router.delete("/attachments/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_attachment(
    attachment_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="attachment_id",
            resource_type="attachment",
            label="EntityAttachment",
            permission="evidence.manage",
            resolve=row_project_id(EntityAttachment),
        ),
    ),
) -> None:
    service.delete_attachment(
        access.session,
        access.principal.tenant_id,
        attachment_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
