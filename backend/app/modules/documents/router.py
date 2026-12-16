"""Document HTTP endpoints: upload, list, audited download, delete."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.pagination import Page, PageParams, build_page, pagination_params
from app.core.tenant_dependencies import (
    CurrentPrincipal,
    TenantAccess,
    _check_permission,
)
from app.modules.documents import access, service
from app.modules.documents.schemas import FileOut

router = APIRouter(prefix="/documents", tags=["documents"])


def document_access(permission: str) -> Callable[..., TenantAccess]:
    """Permission gate for document routes that may be satisfied by a tenant
    grant *or* a project-scoped role grant; precise scope is decided per file
    or per project by ``documents.access``.
    """

    def dependency(
        principal: CurrentPrincipal,
        session: Session = Depends(get_session),
    ) -> TenantAccess:
        access_obj = TenantAccess(principal=principal, session=session)
        if access.has_tenant_permission(principal, permission) or (
            access.project_document_roles_any(session, principal, permission)
        ):
            return access_obj
        _check_permission(access_obj, permission, "endpoint")
        return access_obj

    return dependency


@router.post(
    "",
    response_model=FileOut,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a document",
    description=(
        "Uploads a file as a tenant-public document (no project_id) or a "
        "project document (project_id requires an active project membership "
        "and document.upload). Content is validated server-side (Magic "
        "Number + MIME + extension consistency); disallowed types return 415, "
        "oversized 413, empty/invalid 422."
    ),
)
async def upload_document(
    file: UploadFile = File(...),
    project_id: uuid.UUID | None = Form(default=None),
    access: TenantAccess = Depends(document_access("document.upload")),
) -> FileOut:
    return await service.upload_document(
        access.session,
        access.principal,
        upload=file,
        project_id=project_id,
    )


@router.get(
    "",
    response_model=Page[FileOut],
    summary="List documents in the caller's authorised scope",
    description=(
        "Without project_id returns tenant-public files (if the caller has "
        "tenant document.read) plus files of projects the caller actively "
        "belongs to. With project_id requires project document access; "
        "unauthorised or cross-tenant projects return 404."
    ),
)
def list_documents(
    access: TenantAccess = Depends(document_access("document.read")),
    params: PageParams = Depends(pagination_params),
    project_id: uuid.UUID | None = None,
    keyword: str | None = None,
    status_filter: str | None = Query(default=None, alias="status", max_length=32),
    content_type: str | None = Query(default=None, max_length=120),
    scope: str = Query(default="all", pattern="^(all|public)$"),
    cursor: str | None = Query(default=None, max_length=512),
) -> Page[FileOut]:
    items, total, next_cursor = service.list_documents(
        access.session,
        access.principal,
        project_id=project_id,
        keyword=keyword,
        status_filter=status_filter,
        content_type=content_type,
        scope=scope,
        cursor=cursor,
        offset=params.offset,
        limit=params.limit,
    )
    return build_page(items, total, params, next_cursor=next_cursor)


@router.get(
    "/{file_id}/download",
    summary="Download an authorised document",
    description=(
        "Authorisation is checked before the storage object is opened. "
        "Project files require an active project membership; cross-project "
        "and cross-tenant access returns 404."
    ),
)
def download_document(
    file_id: uuid.UUID,
    access: TenantAccess = Depends(document_access("document.download")),
) -> StreamingResponse:
    file_object, stream = service.get_download(
        access.session,
        access.principal,
        file_id=file_id,
    )
    encoded = quote(file_object.original_name)
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{encoded}",
        "Content-Length": str(file_object.size_bytes),
        "X-Content-SHA256": file_object.sha256,
    }
    return StreamingResponse(stream, media_type=file_object.content_type, headers=headers)


@router.delete(
    "/{file_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Soft delete an unreferenced document",
    description=(
        "Requires document.delete on the document's scope. Files with active "
        "evidence attachments return 409 file_in_use; detach the attachment "
        "first. Physical bytes are reclaimed only by the audited GC lifecycle."
    ),
)
def delete_document(
    file_id: uuid.UUID,
    access: TenantAccess = Depends(document_access("document.delete")),
) -> None:
    service.delete_document(
        access.session,
        access.principal,
        file_id=file_id,
    )
