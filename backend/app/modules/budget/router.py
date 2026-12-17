from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.core.pagination import Page, PageParams, build_page, pagination_params
from app.core.tenant_dependencies import TenantAccess
from app.modules.budget import service
from app.modules.budget.schemas import (
    AdjustmentCreate,
    AdjustmentOut,
    ApprovalOut,
    BudgetSummaryOut,
    BudgetVersionCreate,
    BudgetVersionOut,
    BudgetVersionSummary,
    BudgetVersionUpdate,
    ReviewRequest,
    VersionCompareOut,
)
from app.modules.v010_scope import project_data_access

router = APIRouter(tags=["budget"])


@router.get("/projects/{project_id}/budgets", response_model=BudgetSummaryOut)
def get_budget(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("budget.read"))) -> BudgetSummaryOut:
    return service.get_summary(access.session, access.principal.tenant_id, project_id)


@router.get("/projects/{project_id}/budgets/versions", response_model=Page[BudgetVersionSummary])
def list_versions(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_data_access("budget.read")),
    params: PageParams = Depends(pagination_params),
) -> Page[BudgetVersionSummary]:
    items, total = service.list_versions(access.session, access.principal.tenant_id, project_id, params)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/budgets/versions", response_model=BudgetVersionOut, status_code=status.HTTP_201_CREATED)
def create_version(project_id: uuid.UUID, payload: BudgetVersionCreate, access: TenantAccess = Depends(project_data_access("budget.manage"))) -> BudgetVersionOut:
    return service.create_version(access.session, access.principal, project_id, payload)


@router.get("/projects/{project_id}/budgets/versions/compare", response_model=VersionCompareOut)
def compare_versions(
    project_id: uuid.UUID,
    from_id: uuid.UUID = Query(alias="from"),
    to_id: uuid.UUID = Query(alias="to"),
    access: TenantAccess = Depends(project_data_access("budget.read")),
) -> VersionCompareOut:
    return service.compare_versions(access.session, access.principal.tenant_id, project_id, from_id, to_id)


@router.get("/projects/{project_id}/budgets/versions/{version_id}", response_model=BudgetVersionOut)
def get_version(project_id: uuid.UUID, version_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("budget.read"))) -> BudgetVersionOut:
    return service.get_version(access.session, access.principal.tenant_id, project_id, version_id)


@router.patch("/projects/{project_id}/budgets/versions/{version_id}", response_model=BudgetVersionOut)
def update_version(project_id: uuid.UUID, version_id: uuid.UUID, payload: BudgetVersionUpdate, access: TenantAccess = Depends(project_data_access("budget.manage"))) -> BudgetVersionOut:
    return service.update_version(access.session, access.principal, project_id, version_id, payload)


@router.post("/projects/{project_id}/budgets/versions/{version_id}/submit", response_model=BudgetVersionOut)
def submit_version(project_id: uuid.UUID, version_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("budget.submit"))) -> BudgetVersionOut:
    return service.submit_version(access.session, access.principal, project_id, version_id)


@router.post("/projects/{project_id}/budgets/versions/{version_id}/review", response_model=BudgetVersionOut)
def review_version(project_id: uuid.UUID, version_id: uuid.UUID, payload: ReviewRequest, access: TenantAccess = Depends(project_data_access("budget.review"))) -> BudgetVersionOut:
    return service.review_version(access.session, access.principal, project_id, version_id, payload)


@router.post("/projects/{project_id}/budgets/versions/{version_id}/cancel", response_model=BudgetVersionOut)
def cancel_version(project_id: uuid.UUID, version_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("budget.manage"))) -> BudgetVersionOut:
    return service.cancel_version(access.session, access.principal, project_id, version_id)


@router.get("/projects/{project_id}/budgets/versions/{version_id}/approvals", response_model=list[ApprovalOut])
def list_approvals(project_id: uuid.UUID, version_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("budget.read"))) -> list[ApprovalOut]:
    return service.list_approvals(access.session, access.principal.tenant_id, project_id, version_id)


@router.get("/projects/{project_id}/budgets/adjustments", response_model=Page[AdjustmentOut])
def list_adjustments(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("budget.read")), params: PageParams = Depends(pagination_params)) -> Page[AdjustmentOut]:
    items, total = service.list_adjustments(access.session, access.principal.tenant_id, project_id, params)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/budgets/adjustments", response_model=AdjustmentOut, status_code=status.HTTP_201_CREATED)
def create_adjustment(project_id: uuid.UUID, payload: AdjustmentCreate, access: TenantAccess = Depends(project_data_access("budget.manage"))) -> AdjustmentOut:
    return service.create_adjustment(access.session, access.principal, project_id, payload)


@router.post("/projects/{project_id}/budgets/adjustments/{adjustment_id}/submit", response_model=AdjustmentOut)
def submit_adjustment(project_id: uuid.UUID, adjustment_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("budget.submit"))) -> AdjustmentOut:
    return service.submit_adjustment(access.session, access.principal, project_id, adjustment_id)


@router.post("/projects/{project_id}/budgets/adjustments/{adjustment_id}/review", response_model=AdjustmentOut)
def review_adjustment(project_id: uuid.UUID, adjustment_id: uuid.UUID, payload: ReviewRequest, access: TenantAccess = Depends(project_data_access("budget.review"))) -> AdjustmentOut:
    return service.review_adjustment(access.session, access.principal, project_id, adjustment_id, payload)
