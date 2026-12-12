"""Document HTTP endpoints: upload, list, audited download, delete."""

from __future__ import annotations

import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from fastapi.responses import StreamingResponse

from app.core.pagination import Page, PageParams, build_page, pagination_params
from app.core.tenant_dependencies import TenantAccess, tenant_access
from app.modules.documents import service
from app.modules.documents.schemas import FileOut

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("", response_model=FileOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    project_id: uuid.UUID | None = Form(default=None),
    access: TenantAccess = Depends(tenant_access("document.upload")),
) -> FileOut:
    return await service.upload_document(
        access.session,
        tenant_id=access.principal.tenant_id,
        uploader_user_id=access.principal.user_id,
        uploader_membership_id=access.principal.membership_id,
        upload=file,
        project_id=project_id,
    )


@router.get("", response_model=Page[FileOut])
def list_documents(
    access: TenantAccess = Depends(tenant_access("document.read")),
    params: PageParams = Depends(pagination_params),
    project_id: uuid.UUID | None = None,
) -> Page[FileOut]:
    items, total = service.list_documents(
        access.session,
        access.principal.tenant_id,
        project_id=project_id,
        offset=params.offset,
        limit=params.limit,
    )
    return build_page(items, total, params)


@router.get("/{file_id}/download")
def download_document(
    file_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("document.download")),
) -> StreamingResponse:
    file_object, stream = service.get_download(
        access.session,
        tenant_id=access.principal.tenant_id,
        file_id=file_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
    encoded = quote(file_object.original_name)
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{encoded}",
        "Content-Length": str(file_object.size_bytes),
        "X-Content-SHA256": file_object.sha256,
    }
    return StreamingResponse(stream, media_type=file_object.content_type, headers=headers)


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    file_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("document.delete")),
) -> None:
    service.delete_document(
        access.session,
        tenant_id=access.principal.tenant_id,
        file_id=file_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
