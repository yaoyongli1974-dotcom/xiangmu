"""v0.11.0 business intelligence routers (enterprise, project business, alerts,
cash planning, change impacts, WBS costs)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.core.pagination import PageParams, pagination_params
from app.core.tenant_dependencies import TenantAccess
from app.modules.contracts.access import finance_access
from app.modules.v010_common import audit
from app.modules.v010_scope import project_data_access
from app.modules.workbench import alerts as alert_service
from app.modules.workbench import metrics

enterprise_router = APIRouter(prefix="/workbench/enterprise", tags=["workbench"])
business_router = APIRouter(prefix="/projects/{project_id}/business", tags=["business"])
cash_router = APIRouter(prefix="/projects/{project_id}/cash-planning", tags=["cash-planning"])

enterprise_view = finance_access("business.read")


def _q2(value: Any) -> dict[str, Any]:
    result: dict[str, Any] = metrics._jsonify(value)
    return result


# ---------------------------------------------------------------------------
# Enterprise routes
# ---------------------------------------------------------------------------


@enterprise_router.get("/overview")
def enterprise_overview(
    project_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    access: TenantAccess = Depends(enterprise_view),
) -> dict[str, Any]:
    return metrics.get_enterprise_overview(
        access.session,
        access.principal,
        project_id=project_id,
        date_from=date_from,
        date_to=date_to,
    )


@enterprise_router.get("/projects")
def enterprise_projects(
    params: PageParams = Depends(pagination_params),
    status: str | None = Query(default=None),
    project_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    access: TenantAccess = Depends(enterprise_view),
) -> dict[str, Any]:
    return metrics.get_enterprise_projects(
        access.session,
        access.principal,
        page=params.page,
        page_size=params.page_size,
        status_filter=status,
        project_id=project_id,
        date_from=date_from,
        date_to=date_to,
    )


@enterprise_router.get("/cost-ranking")
def enterprise_cost_ranking(
    metric: str = Query(default="variance"),
    limit: int = Query(default=10, ge=1, le=100),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    access: TenantAccess = Depends(enterprise_view),
) -> dict[str, Any]:
    return {
        "metric": metric,
        "items": metrics.get_enterprise_cost_ranking(
            access.session,
            access.principal,
            metric=metric,
            limit=limit,
            date_from=date_from,
            date_to=date_to,
        ),
    }


@enterprise_router.get("/risk-ranking")
def enterprise_risk_ranking(
    dimension: str = Query(default="risk"),
    limit: int = Query(default=10, ge=1, le=100),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    access: TenantAccess = Depends(enterprise_view),
) -> dict[str, Any]:
    from app.modules.contracts.access import accessible_project_ids

    principal = access.principal
    if dimension not in ("risk", "cash_pressure"):
        from app.core.errors import ValidationError

        raise ValidationError("dimension must be risk|cash_pressure", code="invalid_dimension")
    if dimension == "cash_pressure":
        allowed = accessible_project_ids(access.session, principal, "business.cashflow.read")
        if not ("business.cashflow.read" in principal.permissions or allowed is not None):
            from app.core.tenant_dependencies import _check_permission

            _check_permission(access, "business.cashflow.read", "endpoint")
        items = metrics.get_enterprise_cash_pressure_ranking(access.session, principal, limit=limit)
        return {"dimension": "cash_pressure", "items": items}
    data = metrics.get_enterprise_business_metrics(
        access.session, principal, date_from=date_from, date_to=date_to
    )
    rows = sorted(
        (r for r in data["projects"] if r["risk_count"] > 0),
        key=lambda r: (-int(r["risk_count"]), str(r["id"])),
    )[: max(1, min(limit, 100))]
    items = [
        _q2(
            {
                "project_id": r["id"],
                "code": r["code"],
                "name": r["name"],
                "status": r["status"],
                "risk_count": r["risk_count"],
                "risk_status": r["risk_status"],
                "cost_risk": r["cost_risk"],
                "commitment_over_budget": r["commitment_over_budget"],
                "actual_over_budget": r["actual_over_budget"],
                "unpaid_amount": r["unpaid_amount"],
            }
        )
        for r in rows
    ]
    return {"dimension": "risk", "items": items}


# ---------------------------------------------------------------------------
# Project business routes
# ---------------------------------------------------------------------------


@business_router.get("/overview")
def project_business_overview(
    project_id: uuid.UUID,
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    access: TenantAccess = Depends(project_data_access("business.read")),
) -> dict[str, Any]:
    data = metrics.get_project_business_metrics(
        access.session, access.principal.tenant_id, project_id, date_from=date_from, date_to=date_to
    )
    return _q2(data)


@business_router.get("/profit-forecast")
def project_profit_forecast(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_data_access("business.read")),
) -> dict[str, Any]:
    return _q2(
        metrics.get_project_profit_forecast(access.session, access.principal.tenant_id, project_id)
    )


@business_router.get("/cost-trend")
def project_cost_trend(
    project_id: uuid.UUID,
    granularity: str = Query(default="month"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    access: TenantAccess = Depends(project_data_access("business.read")),
) -> dict[str, Any]:
    return _q2(
        metrics.get_project_cost_trend(
            access.session,
            access.principal.tenant_id,
            project_id,
            granularity=granularity,
            date_from=date_from,
            date_to=date_to,
        )
    )


@business_router.get("/cost-variance")
def project_cost_variance(
    project_id: uuid.UUID,
    dimension: str = Query(default="project"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    access: TenantAccess = Depends(project_data_access("business.read")),
) -> dict[str, Any]:
    return _q2(
        metrics.get_project_cost_variance(
            access.session,
            access.principal.tenant_id,
            project_id,
            dimension=dimension,
            date_from=date_from,
            date_to=date_to,
        )
    )


@business_router.get("/wbs-costs")
def project_wbs_costs(
    project_id: uuid.UUID,
    params: PageParams = Depends(pagination_params),
    include_archived: bool = Query(default=True),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    access: TenantAccess = Depends(project_data_access("business.read")),
) -> dict[str, Any]:
    data = metrics.get_project_wbs_costs(
        access.session,
        access.principal.tenant_id,
        project_id,
        include_archived=include_archived,
        date_from=date_from,
        date_to=date_to,
    )
    nodes = data["nodes"]
    total = len(nodes)
    start = (params.page - 1) * params.page_size
    data["nodes"] = nodes[start : start + params.page_size]
    data["page"] = params.page
    data["page_size"] = params.page_size
    data["total"] = total
    return _q2(data)


@business_router.get("/wbs-costs/{wbs_id}")
def project_wbs_cost_detail(
    project_id: uuid.UUID,
    wbs_id: uuid.UUID,
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    access: TenantAccess = Depends(project_data_access("business.read")),
) -> dict[str, Any]:
    data = metrics.get_project_wbs_cost_detail(
        access.session,
        access.principal.tenant_id,
        project_id,
        wbs_id,
        date_from=date_from,
        date_to=date_to,
    )
    return _q2(data)


@business_router.get("/change-impacts")
def project_change_impacts(
    project_id: uuid.UUID,
    domain: str | None = Query(default=None),
    status: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    params: PageParams = Depends(pagination_params),
    access: TenantAccess = Depends(project_data_access("business.read")),
) -> dict[str, Any]:
    return metrics.get_project_change_impacts(
        access.session,
        access.principal.tenant_id,
        project_id,
        domain=domain,
        status_filter=status,
        date_from=date_from,
        date_to=date_to,
        page=params.page,
        page_size=params.page_size,
    )


@business_router.get("/change-impacts/{domain}/{change_id}")
def project_change_impact_detail(
    project_id: uuid.UUID,
    domain: str,
    change_id: uuid.UUID,
    access: TenantAccess = Depends(project_data_access("business.read")),
) -> dict[str, Any]:
    return metrics.get_project_change_impact_detail(
        access.session, access.principal.tenant_id, project_id, domain, change_id
    )


# ---------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------


class AlertAssignIn(BaseModel):
    assignee_user_id: uuid.UUID
    note: str | None = Field(default=None, max_length=500)


class AlertResolveIn(BaseModel):
    action: str = "resolve"
    note: str | None = Field(default=None, max_length=500)


@business_router.get("/alerts")
def list_project_alerts(
    project_id: uuid.UUID,
    status: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    rule_code: str | None = Query(default=None),
    params: PageParams = Depends(pagination_params),
    access: TenantAccess = Depends(project_data_access("business.alert.read")),
) -> dict[str, Any]:
    return alert_service.list_alerts(
        access.session,
        access.principal.tenant_id,
        project_id,
        status_filter=status,
        severity=severity,
        rule_code=rule_code,
        page=params.page,
        page_size=params.page_size,
    )


@business_router.get("/alerts/{alert_id}")
def get_project_alert(
    project_id: uuid.UUID,
    alert_id: uuid.UUID,
    access: TenantAccess = Depends(project_data_access("business.alert.read")),
) -> dict[str, Any]:
    return alert_service.get_alert_detail(
        access.session, access.principal.tenant_id, project_id, alert_id
    )


@business_router.post("/alerts/{alert_id}/assign")
def assign_project_alert(
    project_id: uuid.UUID,
    alert_id: uuid.UUID,
    payload: AlertAssignIn,
    access: TenantAccess = Depends(project_data_access("business.alert.manage")),
) -> dict[str, Any]:
    data = alert_service.assign_alert(
        access.session,
        access.principal,
        project_id,
        alert_id,
        assignee_user_id=payload.assignee_user_id,
        note=payload.note,
    )
    access.session.commit()
    return data


@business_router.post("/alerts/{alert_id}/resolve")
def resolve_project_alert(
    project_id: uuid.UUID,
    alert_id: uuid.UUID,
    payload: AlertResolveIn,
    access: TenantAccess = Depends(project_data_access("business.alert.manage")),
) -> dict[str, Any]:
    data = alert_service.resolve_alert(
        access.session,
        access.principal,
        project_id,
        alert_id,
        action=payload.action,
        note=payload.note,
    )
    access.session.commit()
    return data


@business_router.post("/alerts/evaluate")
def evaluate_project_alerts(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_data_access("business.alert.manage")),
) -> dict[str, Any]:
    result = alert_service.evaluate_project(
        access.session,
        access.principal.tenant_id,
        project_id,
        actor_user_id=access.principal.user_id,
    )
    audit(
        access.session,
        access.principal,
        "business_alert.evaluate",
        "project",
        project_id,
        dict(result),
    )
    access.session.commit()
    return result


# ---------------------------------------------------------------------------
# Cash planning
# ---------------------------------------------------------------------------


@cash_router.get("/overview")
def cash_planning_overview(
    project_id: uuid.UUID,
    as_of: date | None = Query(default=None),
    access: TenantAccess = Depends(project_data_access("business.cashflow.read")),
) -> dict[str, Any]:
    return _q2(
        metrics.get_project_cash_overview(
            access.session, access.principal.tenant_id, project_id, as_of=as_of
        )
    )


@cash_router.get("/aging")
def cash_planning_aging(
    project_id: uuid.UUID,
    as_of: date | None = Query(default=None),
    group_by: str = Query(default="none"),
    params: PageParams = Depends(pagination_params),
    access: TenantAccess = Depends(project_data_access("business.cashflow.read")),
) -> dict[str, Any]:
    return metrics.get_project_cash_aging(
        access.session,
        access.principal.tenant_id,
        project_id,
        as_of=as_of,
        group_by=group_by,
        page=params.page,
        page_size=params.page_size,
    )


@cash_router.get("/forecast")
def cash_planning_forecast(
    project_id: uuid.UUID,
    as_of: date | None = Query(default=None),
    access: TenantAccess = Depends(project_data_access("business.cashflow.read")),
) -> dict[str, Any]:
    return _q2(
        metrics.get_project_cash_forecast(
            access.session, access.principal.tenant_id, project_id, as_of=as_of
        )
    )
