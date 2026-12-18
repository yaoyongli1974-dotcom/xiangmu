from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field

from app.core.pagination import PageParams, pagination_params
from app.core.tenant_dependencies import TenantAccess
from app.modules.cost import quadrants
from app.modules.v010_scope import project_data_access

router = APIRouter(tags=["cost-quadrants"])


class ResolveIssueRequest(BaseModel):
    action: Annotated[str, Field(pattern="^(resolve|ignore)$")]
    note: Annotated[str, Field(min_length=1, max_length=1000)]


@router.get("/projects/{project_id}/cost/four-quadrants")
def four_quadrants(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_data_access("cost.read")),
    cost_category_id: uuid.UUID | None = Query(default=None),
    wbs_node_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    group_by: str | None = Query(default=None),
) -> dict[str, Any]:
    return quadrants.four_quadrants(
        access.session, access.principal.tenant_id, project_id,
        cost_category_id=cost_category_id, wbs_node_id=wbs_node_id,
        date_from=date_from, date_to=date_to, group_by=group_by,
    )


@router.get("/projects/{project_id}/cost/quadrants/detail")
def quadrant_detail(
    project_id: uuid.UUID,
    quadrant: str = Query(...),
    access: TenantAccess = Depends(project_data_access("cost.read")),
    params: PageParams = Depends(pagination_params),
) -> dict[str, Any]:
    items, total = quadrants.ledger_detail(access.session, access.principal.tenant_id, project_id, quadrant, params)
    return {"items": items, "page": params.page, "page_size": params.page_size, "total": total, "next_cursor": None}


@router.get("/projects/{project_id}/cost/reconciliations")
def list_reconciliations(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("cost.read")), params: PageParams = Depends(pagination_params)) -> dict[str, Any]:
    items, total = quadrants.list_reconciliation_runs(access.session, access.principal.tenant_id, project_id, params)
    return {"items": items, "page": params.page, "page_size": params.page_size, "total": total, "next_cursor": None}


@router.post("/projects/{project_id}/cost/reconciliations", status_code=status.HTTP_201_CREATED)
def run_reconciliation(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("cost.reconcile"))) -> dict[str, Any]:
    return quadrants.run_reconciliation(access.session, access.principal, project_id)


@router.get("/projects/{project_id}/cost/reconciliations/{run_id}")
def get_reconciliation(project_id: uuid.UUID, run_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("cost.read"))) -> dict[str, Any]:
    return quadrants.get_reconciliation_run(access.session, access.principal.tenant_id, project_id, run_id)


@router.get("/projects/{project_id}/cost/reconciliation/issues")
def list_reconciliation_issues(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("cost.read")), params: PageParams = Depends(pagination_params), status_filter: str | None = Query(default=None, alias="status")) -> dict[str, Any]:
    items, total = quadrants.reconciliation_issues(access.session, access.principal.tenant_id, project_id, params, status_filter=status_filter)
    return {"items": items, "page": params.page, "page_size": params.page_size, "total": total, "next_cursor": None}


@router.post("/projects/{project_id}/cost/reconciliation/issues/{issue_id}/resolve")
def resolve_issue(project_id: uuid.UUID, issue_id: uuid.UUID, payload: ResolveIssueRequest, access: TenantAccess = Depends(project_data_access("cost.reconcile"))) -> dict[str, Any]:
    return quadrants.resolve_issue(access.session, access.principal, project_id, issue_id, action=payload.action, note=payload.note)
