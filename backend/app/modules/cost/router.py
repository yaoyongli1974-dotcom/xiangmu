"""Cost category and project cost record HTTP endpoints."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, status

from app.core.pagination import Page, PageParams, build_page, pagination_params
from app.core.tenant_dependencies import (
    TenantAccess,
    project_access,
    project_access_by_row,
    tenant_access,
)
from app.modules.contracts.access import cost_record_project_id
from app.modules.cost import service
from app.modules.cost.schemas import (
    CostCategoryCreate,
    CostCategoryOut,
    CostCategoryUpdate,
    CostHistoryOut,
    CostRecordCreate,
    CostRecordOut,
    CostRecordUpdate,
    CostReversalRequest,
    CostSummaryOut,
)

router = APIRouter(tags=["cost"])

record_read_row = project_access_by_row(
    path_param="record_id",
    resource_type="cost_record",
    label="Cost record",
    permission="cost.read",
    resolve=cost_record_project_id,
)
record_manage_row = project_access_by_row(
    path_param="record_id",
    resource_type="cost_record",
    label="Cost record",
    permission="cost.manage",
    resolve=cost_record_project_id,
)
record_confirm_row = project_access_by_row(
    path_param="record_id",
    resource_type="cost_record",
    label="Cost record",
    permission="cost.confirm",
    resolve=cost_record_project_id,
)


@router.get("/cost-categories", response_model=list[CostCategoryOut])
def list_categories(
    access: TenantAccess = Depends(tenant_access("cost.read")),
) -> list[CostCategoryOut]:
    return service.list_categories(access.session, access.principal.tenant_id)


@router.post(
    "/cost-categories",
    response_model=CostCategoryOut,
    status_code=status.HTTP_201_CREATED,
)
def create_category(
    payload: CostCategoryCreate,
    access: TenantAccess = Depends(tenant_access("cost.manage")),
) -> CostCategoryOut:
    return service.create_category(access.session, access.principal, payload)


@router.patch("/cost-categories/{category_id}", response_model=CostCategoryOut)
def update_category(
    category_id: uuid.UUID,
    payload: CostCategoryUpdate,
    access: TenantAccess = Depends(tenant_access("cost.manage")),
) -> CostCategoryOut:
    return service.update_category(access.session, access.principal, category_id, payload)


@router.get("/projects/{project_id}/cost-records", response_model=Page[CostRecordOut])
def list_project_cost_records(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("cost.read")),
    params: PageParams = Depends(pagination_params),
    status_filter: str | None = Query(default=None, alias="status"),
    category_id: uuid.UUID | None = Query(default=None),
    contract_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
) -> Page[CostRecordOut]:
    items, total = service.list_records(
        access.session,
        access.principal,
        project_id,
        params,
        status_filter=status_filter,
        category_id=category_id,
        contract_id=contract_id,
        date_from=date_from,
        date_to=date_to,
    )
    return build_page(items, total, params)


@router.post(
    "/projects/{project_id}/cost-records",
    response_model=CostRecordOut,
    status_code=status.HTTP_201_CREATED,
)
def create_cost_record(
    project_id: uuid.UUID,
    payload: CostRecordCreate,
    access: TenantAccess = Depends(project_access("cost.manage")),
) -> CostRecordOut:
    return service.create_record(access.session, access.principal, project_id, payload)


@router.get("/cost-records/{record_id}", response_model=CostRecordOut)
def get_cost_record(
    record_id: uuid.UUID,
    access: TenantAccess = Depends(record_read_row),
) -> CostRecordOut:
    return service.get_record(access.session, access.principal, record_id)


@router.patch("/cost-records/{record_id}", response_model=CostRecordOut)
def update_cost_record(
    record_id: uuid.UUID,
    payload: CostRecordUpdate,
    access: TenantAccess = Depends(record_manage_row),
) -> CostRecordOut:
    return service.update_record(access.session, access.principal, record_id, payload)


@router.post("/cost-records/{record_id}/submit", response_model=CostRecordOut)
def submit_cost_record(
    record_id: uuid.UUID,
    access: TenantAccess = Depends(record_manage_row),
) -> CostRecordOut:
    return service.submit_record(access.session, access.principal, record_id)


@router.post("/cost-records/{record_id}/confirm", response_model=CostRecordOut)
def confirm_cost_record(
    record_id: uuid.UUID,
    access: TenantAccess = Depends(record_confirm_row),
) -> CostRecordOut:
    return service.confirm_record(access.session, access.principal, record_id)


@router.post("/cost-records/{record_id}/reverse", response_model=CostRecordOut)
def reverse_cost_record(
    record_id: uuid.UUID,
    payload: CostReversalRequest,
    access: TenantAccess = Depends(record_confirm_row),
) -> CostRecordOut:
    return service.reverse_record(access.session, access.principal, record_id, payload.reason)


@router.get("/cost-records/{record_id}/history", response_model=list[CostHistoryOut])
def list_cost_history(
    record_id: uuid.UUID,
    access: TenantAccess = Depends(record_read_row),
) -> list[CostHistoryOut]:
    return service.list_history(access.session, access.principal, record_id)


@router.get("/projects/{project_id}/cost-summary", response_model=CostSummaryOut)
def project_cost_summary(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("cost.read")),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
) -> CostSummaryOut:
    return service.project_cost_summary(
        access.session,
        access.principal.tenant_id,
        project_id,
        date_from=date_from,
        date_to=date_to,
    )
