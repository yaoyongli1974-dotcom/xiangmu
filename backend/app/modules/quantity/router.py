"""Quantity HTTP endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.core.pagination import Page, PageParams, build_page, pagination_params
from app.core.tenant_dependencies import (
    TenantAccess,
    project_access,
    project_access_by_row,
    row_project_id,
)
from app.modules.quantity import service
from app.modules.quantity.models import QuantityItem, QuantityProgressEntry
from app.modules.quantity.schemas import (
    ProgressCancel,
    ProgressEntryOut,
    ProgressHistoryOut,
    ProgressReview,
    ProgressSubmit,
    QuantityApprove,
    QuantityItemCreate,
    QuantityItemOut,
    QuantityItemUpdate,
    QuantityRevisionOut,
    TaskQuantityLinkOut,
)

router = APIRouter(tags=["quantities"])


@router.get("/projects/{project_id}/quantities", response_model=Page[QuantityItemOut])
def list_items(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("quantity.read")),
    params: PageParams = Depends(pagination_params),
    status_filter: str | None = Query(default=None, alias="status"),
    wbs_node_id: uuid.UUID | None = Query(default=None),
    q: str | None = Query(default=None),
) -> Page[QuantityItemOut]:
    items, total = service.list_items(
        access.session,
        access.principal.tenant_id,
        project_id,
        status=status_filter,
        wbs_node_id=wbs_node_id,
        q=q,
        offset=params.offset,
        limit=params.limit,
    )
    return build_page(items, total, params)


@router.post(
    "/projects/{project_id}/quantities",
    response_model=QuantityItemOut,
    status_code=status.HTTP_201_CREATED,
)
def create_item(
    project_id: uuid.UUID,
    payload: QuantityItemCreate,
    access: TenantAccess = Depends(project_access("quantity.manage")),
) -> QuantityItemOut:
    return service.create_item(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/quantities/{quantity_id}", response_model=QuantityItemOut)
def get_item(
    quantity_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="quantity_id",
            resource_type="quantity",
            label="QuantityItem",
            permission="quantity.read",
            resolve=row_project_id(QuantityItem),
        ),
    ),
) -> QuantityItemOut:
    project_id = service._project_of_item(
        access.session, access.principal.tenant_id, quantity_id
    )
    return service.get_item(
        access.session, access.principal.tenant_id, project_id, quantity_id
    )


@router.patch("/quantities/{quantity_id}", response_model=QuantityItemOut)
def update_item(
    quantity_id: uuid.UUID,
    payload: QuantityItemUpdate,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="quantity_id",
            resource_type="quantity",
            label="QuantityItem",
            permission="quantity.manage",
            resolve=row_project_id(QuantityItem),
        ),
    ),
) -> QuantityItemOut:
    project_id = service._project_of_item(
        access.session, access.principal.tenant_id, quantity_id
    )
    return service.update_item(
        access.session,
        access.principal.tenant_id,
        project_id,
        quantity_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/quantities/{quantity_id}/approve", response_model=QuantityItemOut)
def approve_item(
    quantity_id: uuid.UUID,
    payload: QuantityApprove,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="quantity_id",
            resource_type="quantity",
            label="QuantityItem",
            permission="quantity.approve",
            resolve=row_project_id(QuantityItem),
        ),
    ),
) -> QuantityItemOut:
    project_id = service._project_of_item(
        access.session, access.principal.tenant_id, quantity_id
    )
    return service.approve_item(
        access.session,
        access.principal.tenant_id,
        project_id,
        quantity_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get(
    "/quantities/{quantity_id}/revisions", response_model=list[QuantityRevisionOut]
)
def list_revisions(
    quantity_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="quantity_id",
            resource_type="quantity",
            label="QuantityItem",
            permission="quantity.read",
            resolve=row_project_id(QuantityItem),
        ),
    ),
) -> list[QuantityRevisionOut]:
    project_id = service._project_of_item(
        access.session, access.principal.tenant_id, quantity_id
    )
    return service.list_revisions(
        access.session, access.principal.tenant_id, project_id, quantity_id
    )


@router.get(
    "/quantities/{quantity_id}/progress", response_model=Page[ProgressEntryOut]
)
def list_progress(
    quantity_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="quantity_id",
            resource_type="quantity",
            label="QuantityItem",
            permission="quantity.read",
            resolve=row_project_id(QuantityItem),
        ),
    ),
    params: PageParams = Depends(pagination_params),
    status_filter: str | None = Query(default=None, alias="status"),
) -> Page[ProgressEntryOut]:
    project_id = service._project_of_item(
        access.session, access.principal.tenant_id, quantity_id
    )
    items, total = service.list_progress(
        access.session,
        access.principal.tenant_id,
        project_id,
        quantity_id,
        status=status_filter,
        offset=params.offset,
        limit=params.limit,
    )
    return build_page(items, total, params)


@router.post(
    "/quantities/{quantity_id}/progress",
    response_model=ProgressEntryOut,
    status_code=status.HTTP_201_CREATED,
)
def submit_progress(
    quantity_id: uuid.UUID,
    payload: ProgressSubmit,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="quantity_id",
            resource_type="quantity",
            label="QuantityItem",
            permission="quantity.manage",
            resolve=row_project_id(QuantityItem),
        ),
    ),
) -> ProgressEntryOut:
    project_id = service._project_of_item(
        access.session, access.principal.tenant_id, quantity_id
    )
    return service.submit_progress(
        access.session,
        access.principal.tenant_id,
        project_id,
        quantity_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post(
    "/quantity-progress/{entry_id}/confirm", response_model=ProgressEntryOut
)
def confirm_progress(
    entry_id: uuid.UUID,
    payload: ProgressReview,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="entry_id",
            resource_type="quantity_progress",
            label="QuantityProgressEntry",
            permission="quantity.approve",
            resolve=row_project_id(QuantityProgressEntry),
        ),
    ),
) -> ProgressEntryOut:
    return service.confirm_progress(
        access.session,
        access.principal.tenant_id,
        entry_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/quantity-progress/{entry_id}/reject", response_model=ProgressEntryOut)
def reject_progress(
    entry_id: uuid.UUID,
    payload: ProgressReview,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="entry_id",
            resource_type="quantity_progress",
            label="QuantityProgressEntry",
            permission="quantity.approve",
            resolve=row_project_id(QuantityProgressEntry),
        ),
    ),
) -> ProgressEntryOut:
    return service.reject_progress(
        access.session,
        access.principal.tenant_id,
        entry_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/quantity-progress/{entry_id}/cancel", response_model=ProgressEntryOut)
def cancel_progress(
    entry_id: uuid.UUID,
    payload: ProgressCancel,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="entry_id",
            resource_type="quantity_progress",
            label="QuantityProgressEntry",
            permission="quantity.manage",
            resolve=row_project_id(QuantityProgressEntry),
        ),
    ),
) -> ProgressEntryOut:
    return service.cancel_progress(
        access.session,
        access.principal.tenant_id,
        entry_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get(
    "/quantity-progress/{entry_id}/history", response_model=list[ProgressHistoryOut]
)
def progress_history(
    entry_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="entry_id",
            resource_type="quantity_progress",
            label="QuantityProgressEntry",
            permission="quantity.read",
            resolve=row_project_id(QuantityProgressEntry),
        ),
    ),
) -> list[ProgressHistoryOut]:
    return service.list_progress_history(
        access.session, access.principal.tenant_id, entry_id
    )


@router.get(
    "/quantities/{quantity_id}/tasks", response_model=list[TaskQuantityLinkOut]
)
def list_task_links(
    quantity_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="quantity_id",
            resource_type="quantity",
            label="QuantityItem",
            permission="quantity.read",
            resolve=row_project_id(QuantityItem),
        ),
    ),
) -> list[TaskQuantityLinkOut]:
    project_id = service._project_of_item(
        access.session, access.principal.tenant_id, quantity_id
    )
    return service.list_task_links(
        access.session, access.principal.tenant_id, project_id, quantity_id
    )


@router.post(
    "/quantities/{quantity_id}/tasks/{task_id}",
    response_model=TaskQuantityLinkOut,
    status_code=status.HTTP_201_CREATED,
)
def link_task(
    quantity_id: uuid.UUID,
    task_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="quantity_id",
            resource_type="quantity",
            label="QuantityItem",
            permission="quantity.manage",
            resolve=row_project_id(QuantityItem),
        ),
    ),
) -> TaskQuantityLinkOut:
    project_id = service._project_of_item(
        access.session, access.principal.tenant_id, quantity_id
    )
    return service.link_task(
        access.session,
        access.principal.tenant_id,
        project_id,
        quantity_id,
        task_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.delete(
    "/quantities/{quantity_id}/tasks/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def unlink_task(
    quantity_id: uuid.UUID,
    task_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="quantity_id",
            resource_type="quantity",
            label="QuantityItem",
            permission="quantity.manage",
            resolve=row_project_id(QuantityItem),
        ),
    ),
) -> None:
    project_id = service._project_of_item(
        access.session, access.principal.tenant_id, quantity_id
    )
    service.unlink_task(
        access.session,
        access.principal.tenant_id,
        project_id,
        quantity_id,
        task_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
