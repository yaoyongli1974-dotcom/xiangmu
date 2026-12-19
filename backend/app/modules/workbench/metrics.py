"""Unified business metrics service (ADR-001).

Single source of truth for enterprise/project business indicators. Reuses
``cost.quadrants.four_quadrants`` and ``budget.service.effective_budget_totals``
for project-level metrics and performs batch SQL aggregation (GROUP BY) for
enterprise-level metrics so that a tenant with many projects never triggers an
N+1 query pattern.

All amounts are Decimal quantized to 2 decimals (``q2``). Every formula follows
``docs/releases/v0.11.0/METRIC_DICTIONARY.md``; routers must not recompute them.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError
from app.modules.cost import quadrants
from app.modules.v010_common import ZERO, q2, q4

DEFAULT_CASH_FORECAST_DAYS = (30, 60, 90)
AGING_BUCKETS = ("未到期", "逾期1-30天", "逾期31-60天", "逾期61-90天", "逾期90天以上")

# Assumption parameters for the open-commitment cash forecast (ADR-003):
# unfulfilled commitments that have not become payables are assumed to turn
# into cash outflows equally distributed inside this window from the as_of date.
FORECAST_OPEN_COMMITMENT_WINDOW_DAYS = 90

METRIC_NOTE = "登记口径毛利=当前合同金额-累计确认成本，不等同于财务会计利润"
FORECAST_METRIC_NOTE = "预计毛利为经营预测口径（承诺法），不等同于法定会计利润"
EAC_BASIS = "commitment"


def _q(value: Any) -> Decimal:
    return q2(Decimal(str(value or 0)))


def _ratio(numerator: Decimal, denominator: Decimal) -> str | None:
    if denominator is None or q2(denominator) == ZERO:
        return None
    return str(q2(numerator / denominator))


def _today_utc() -> date:
    return datetime.now(UTC).date()


def _date_bounds(
    date_from: date | None, date_to: date | None
) -> tuple[datetime | None, datetime | None]:
    start = datetime.combine(date_from, datetime.min.time(), tzinfo=UTC) if date_from else None
    end = datetime.combine(date_to, datetime.max.time(), tzinfo=UTC) if date_to else None
    return start, end


# ---------------------------------------------------------------------------
# Project scope (permission-aware)
# ---------------------------------------------------------------------------


def visible_project_ids(
    session: Session, principal: Any, permission: str, project_id: uuid.UUID | None = None
) -> list[uuid.UUID] | None:
    """Project ids visible to the caller for ``permission``.

    ``None`` means tenant-wide (tenant owner/admin). When ``project_id`` is
    supplied and not visible the project is reported as not found (existence is
    never leaked across projects).
    """
    from app.modules.contracts.access import accessible_project_ids
    from app.modules.project.models import Project

    allowed = accessible_project_ids(session, principal, permission)
    if project_id is not None:
        if allowed is not None and project_id not in allowed:
            raise NotFoundError("Project not found")
        return allowed
    if allowed is None:
        stmt = select(Project.id).where(
            Project.tenant_id == principal.tenant_id, Project.deleted_at.is_(None)
        )
        return [row[0] for row in session.execute(stmt).all()]
    return allowed


# ---------------------------------------------------------------------------
# Batch aggregation helpers (enterprise)
# ---------------------------------------------------------------------------


def _batch_budget(
    session: Session, tenant_id: uuid.UUID, project_ids: list[uuid.UUID]
) -> dict[uuid.UUID, Decimal]:
    from app.modules.budget.models import ProjectBudget, ProjectBudgetItem

    if not project_ids:
        return {}
    rows = session.execute(
        select(ProjectBudget.project_id, func.coalesce(func.sum(ProjectBudgetItem.amount), 0))
        .join(ProjectBudgetItem, ProjectBudgetItem.version_id == ProjectBudget.effective_version_id)
        .where(
            ProjectBudget.tenant_id == tenant_id,
            ProjectBudget.project_id.in_(project_ids),
            ProjectBudget.effective_version_id.is_not(None),
        )
        .group_by(ProjectBudget.project_id)
    ).all()
    return {row[0]: _q(row[1]) for row in rows}


def _batch_commitment(
    session: Session, tenant_id: uuid.UUID, project_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Decimal]]:
    from app.modules.cost.models import CostCommitment

    if not project_ids:
        return {}
    rows = session.execute(
        select(
            CostCommitment.project_id,
            func.coalesce(func.sum(CostCommitment.commitment_amount), 0),
            func.coalesce(func.sum(CostCommitment.fulfilled_amount), 0),
        )
        .where(
            CostCommitment.tenant_id == tenant_id,
            CostCommitment.project_id.in_(project_ids),
            CostCommitment.status.in_(("active", "closed")),
        )
        .group_by(CostCommitment.project_id)
    ).all()
    result: dict[uuid.UUID, dict[str, Decimal]] = {}
    for pid, total, fulfilled in rows:
        t = _q(total)
        f = _q(fulfilled)
        result[pid] = {"commitment": t, "fulfilled": f, "open": q2(t - f)}
    return result


def _batch_actual(
    session: Session,
    tenant_id: uuid.UUID,
    project_ids: list[uuid.UUID],
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[uuid.UUID, dict[str, Decimal]]:
    from app.modules.cost.models import CostEntry, ProjectCostRecord

    if not project_ids:
        return {}
    signed = case((CostEntry.entry_type == "actual", CostEntry.amount), else_=-CostEntry.amount)
    entry_conditions = [CostEntry.tenant_id == tenant_id, CostEntry.project_id.in_(project_ids)]
    if date_from:
        entry_conditions.append(CostEntry.occurred_at >= date_from)
    if date_to:
        entry_conditions.append(CostEntry.occurred_at <= date_to)
    entry_rows = session.execute(
        select(CostEntry.project_id, func.coalesce(func.sum(signed), 0))
        .where(*entry_conditions)
        .group_by(CostEntry.project_id)
    ).all()
    legacy_conditions = [
        ProjectCostRecord.tenant_id == tenant_id,
        ProjectCostRecord.project_id.in_(project_ids),
        ProjectCostRecord.status.in_(("confirmed", "submitted", "draft")),
    ]
    if date_from:
        legacy_conditions.append(ProjectCostRecord.occurred_at >= date_from)
    if date_to:
        legacy_conditions.append(ProjectCostRecord.occurred_at <= date_to)
    legacy_rows = session.execute(
        select(
            ProjectCostRecord.project_id,
            func.coalesce(
                func.sum(
                    case(
                        (ProjectCostRecord.status == "confirmed", ProjectCostRecord.amount), else_=0
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            ProjectCostRecord.status.in_(("draft", "submitted")),
                            ProjectCostRecord.amount,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
        )
        .where(*legacy_conditions)
        .group_by(ProjectCostRecord.project_id)
    ).all()
    out: dict[uuid.UUID, dict[str, Decimal]] = {}
    for pid, amount in entry_rows:
        out.setdefault(pid, {"business": ZERO, "legacy": ZERO, "legacy_unconfirmed": ZERO})[
            "business"
        ] = _q(amount)
    for pid, confirmed, unconfirmed in legacy_rows:
        b = out.setdefault(pid, {"business": ZERO, "legacy": ZERO, "legacy_unconfirmed": ZERO})
        b["legacy"] = _q(confirmed)
        b["legacy_unconfirmed"] = _q(unconfirmed)
    return out


def _batch_pending_commitment(
    session: Session, tenant_id: uuid.UUID, project_ids: list[uuid.UUID]
) -> dict[uuid.UUID, Decimal]:
    from app.modules.labor.models import LaborContract
    from app.modules.procurement.models import PurchaseOrder
    from app.modules.subcontract.models import Subcontract

    if not project_ids:
        return {}
    out: dict[uuid.UUID, Decimal] = {}

    def add(rows: Any) -> None:
        for pid, amount in rows:
            out[pid] = q2(out.get(pid, ZERO) + _q(amount))

    add(
        session.execute(
            select(PurchaseOrder.project_id, func.coalesce(func.sum(PurchaseOrder.order_amount), 0))
            .where(
                PurchaseOrder.tenant_id == tenant_id,
                PurchaseOrder.project_id.in_(project_ids),
                PurchaseOrder.status == "submitted",
            )
            .group_by(PurchaseOrder.project_id)
        ).all()
    )
    add(
        session.execute(
            select(Subcontract.project_id, func.coalesce(func.sum(Subcontract.contract_amount), 0))
            .where(
                Subcontract.tenant_id == tenant_id,
                Subcontract.project_id.in_(project_ids),
                Subcontract.status == "submitted",
            )
            .group_by(Subcontract.project_id)
        ).all()
    )
    add(
        session.execute(
            select(
                LaborContract.project_id, func.coalesce(func.sum(LaborContract.contract_amount), 0)
            )
            .where(
                LaborContract.tenant_id == tenant_id,
                LaborContract.project_id.in_(project_ids),
                LaborContract.status == "submitted",
            )
            .group_by(LaborContract.project_id)
        ).all()
    )
    return out


def _batch_payables(
    session: Session, tenant_id: uuid.UUID, project_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Decimal]]:
    from app.modules.payables.models import (
        AccountPayable,
        PayableItem,
        PaymentApplication,
        PaymentApplicationItem,
        PaymentReversal,
        SupplierPayment,
    )

    if not project_ids:
        return {}
    out: dict[uuid.UUID, dict[str, Decimal]] = {}

    def bucket(pid: uuid.UUID) -> dict[str, Decimal]:
        return out.setdefault(
            pid,
            {
                "total_payable": ZERO,
                "paid": ZERO,
                "reversal": ZERO,
                "approved": ZERO,
                "applied_open": ZERO,
            },
        )

    rows = session.execute(
        select(
            AccountPayable.project_id,
            func.coalesce(func.sum(PayableItem.amount), 0),
            func.coalesce(func.sum(PayableItem.amount - PayableItem.paid_amount), 0),
        )
        .join(AccountPayable, AccountPayable.id == PayableItem.payable_id)
        .where(
            AccountPayable.tenant_id == tenant_id,
            AccountPayable.project_id.in_(project_ids),
            AccountPayable.status != "cancelled",
            PayableItem.status != "cancelled",
        )
        .group_by(AccountPayable.project_id)
    ).all()
    for pid, total, open_amount in rows:
        b = bucket(pid)
        b["total_payable"] = _q(total)
        b["applied_open"] = _q(open_amount)
    paid_rows = session.execute(
        select(
            SupplierPayment.project_id,
            func.coalesce(func.sum(SupplierPayment.amount - SupplierPayment.reversed_amount), 0),
        )
        .where(SupplierPayment.tenant_id == tenant_id, SupplierPayment.project_id.in_(project_ids))
        .group_by(SupplierPayment.project_id)
    ).all()
    for pid, paid in paid_rows:
        bucket(pid)["paid"] = _q(paid)
    reversal_rows = session.execute(
        select(PaymentReversal.project_id, func.coalesce(func.sum(PaymentReversal.amount), 0))
        .where(PaymentReversal.tenant_id == tenant_id, PaymentReversal.project_id.in_(project_ids))
        .group_by(PaymentReversal.project_id)
    ).all()
    for pid, amount in reversal_rows:
        bucket(pid)["reversal"] = _q(amount)
    approved_rows = session.execute(
        select(
            PaymentApplication.project_id,
            func.coalesce(func.sum(PaymentApplicationItem.approved_amount), 0),
        )
        .join(PaymentApplication, PaymentApplication.id == PaymentApplicationItem.application_id)
        .where(
            PaymentApplication.tenant_id == tenant_id,
            PaymentApplication.project_id.in_(project_ids),
            PaymentApplication.status == "approved",
        )
        .group_by(PaymentApplication.project_id)
    ).all()
    for pid, amount in approved_rows:
        bucket(pid)["approved"] = _q(amount)
    return out


def _batch_contracts(
    session: Session,
    tenant_id: uuid.UUID,
    project_ids: list[uuid.UUID],
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[uuid.UUID, dict[str, Any]]:
    from app.modules.contracts.models import Contract, PaymentPlan, PaymentReceipt

    if not project_ids:
        return {}
    out: dict[uuid.UUID, dict[str, Any]] = {}
    contract_conditions: list[Any] = [
        Contract.tenant_id == tenant_id,
        Contract.project_id.in_(project_ids),
        Contract.status == "active",
    ]
    receipt_conditions: list[Any] = [
        PaymentReceipt.tenant_id == tenant_id,
        PaymentReceipt.status == "active",
        Contract.tenant_id == tenant_id,
        Contract.project_id.in_(project_ids),
    ]
    plan_conditions: list[Any] = [
        PaymentPlan.tenant_id == tenant_id,
        PaymentPlan.status != "cancelled",
        Contract.tenant_id == tenant_id,
        Contract.project_id.in_(project_ids),
    ]
    start, end = _date_bounds(date_from, date_to)
    if start is not None:
        contract_conditions.append(Contract.created_at >= start)
        receipt_conditions.append(PaymentReceipt.received_at >= start.date())
        plan_conditions.append(PaymentPlan.planned_date >= start.date())
    if end is not None:
        contract_conditions.append(Contract.created_at <= end)
        receipt_conditions.append(PaymentReceipt.received_at <= end.date())
        plan_conditions.append(PaymentPlan.planned_date <= end.date())
    rows = session.execute(
        select(
            Contract.project_id,
            func.coalesce(func.sum(Contract.original_amount), 0),
            func.coalesce(func.sum(Contract.current_amount), 0),
            func.count(),
        )
        .where(*contract_conditions)
        .group_by(Contract.project_id)
    ).all()
    for pid, original, current, count in rows:
        out[pid] = {"original": _q(original), "current": _q(current), "count": int(count)}
    incomplete_rows = session.execute(
        select(Contract.project_id, func.count())
        .where(
            *contract_conditions,
            (func.coalesce(Contract.counterparty_name, "") == "")
            | Contract.signed_at.is_(None)
            | Contract.effective_at.is_(None)
            | (Contract.original_amount <= 0),
        )
        .group_by(Contract.project_id)
    ).all()
    for pid, count in incomplete_rows:
        out.setdefault(pid, {"original": ZERO, "current": ZERO, "count": 0, "incomplete": 0})[
            "incomplete"
        ] = int(count)
    received_rows = session.execute(
        select(
            Contract.project_id,
            func.coalesce(func.sum(PaymentReceipt.received_amount), 0),
        )
        .join(Contract, Contract.id == PaymentReceipt.contract_id)
        .where(*receipt_conditions)
        .group_by(Contract.project_id)
    ).all()
    for pid, amount in received_rows:
        out.setdefault(pid, {"original": ZERO, "current": ZERO, "count": 0})["received"] = _q(
            amount
        )
    planned_rows = session.execute(
        select(
            Contract.project_id,
            func.coalesce(func.sum(PaymentPlan.planned_amount), 0),
        )
        .join(Contract, Contract.id == PaymentPlan.contract_id)
        .where(*plan_conditions)
        .group_by(Contract.project_id)
    ).all()
    for pid, amount in planned_rows:
        out.setdefault(pid, {"original": ZERO, "current": ZERO, "count": 0})["planned"] = _q(amount)
    return out


def _project_four_quadrant_metrics(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Decimal | bool]:
    data = quadrants.four_quadrants(
        session, tenant_id, project_id, date_from=date_from, date_to=date_to
    )
    return {
        "budget_amount": _q(data["budget_amount"]),
        "pending_commitment_amount": _q(data["pending_commitment_amount"]),
        "commitment_amount": _q(data["commitment_amount"]),
        "fulfilled_commitment_amount": _q(data["fulfilled_commitment_amount"]),
        "open_commitment_amount": _q(data["open_commitment_amount"]),
        "actual_amount": _q(data["actual_amount"]),
        "business_actual_amount": _q(data["business_actual_amount"]),
        "legacy_manual_actual_amount": _q(data["legacy_manual_actual_amount"]),
        "paid_amount": _q(data["paid_amount"]),
        "budget_remaining": _q(data["budget_remaining"]),
        "commitment_over_budget": bool(data["commitment_over_budget"]),
        "actual_over_budget": bool(data["actual_over_budget"]),
        "unpaid_amount": _q(data["unpaid_amount"]),
        "payable_total_amount": _q(data["payable_total_amount"]),
        "applied_payment_amount": _q(data["applied_payment_amount"]),
        "approved_payment_amount": _q(data["approved_payment_amount"]),
        "approved_unpaid_amount": _q(data["approved_unpaid_amount"]),
        "payable_unpaid_amount": _q(data["payable_unpaid_amount"]),
        "reversal_amount": _q(data["reversal_amount"]),
    }


# ---------------------------------------------------------------------------
# EAC / profit forecast (ADR-002)
# ---------------------------------------------------------------------------


def compute_eac(actual: Decimal, open_commitment: Decimal) -> Decimal:
    eac = q2(actual + open_commitment)
    return max(eac, q2(actual))


def _forecast_from_metrics(
    metrics: dict[str, Any], current_contract_amount: Decimal, *, has_effective_budget: bool
) -> dict[str, Any]:
    actual = q2(metrics["actual_amount"])
    open_commitment = q2(metrics["open_commitment_amount"])
    eac = compute_eac(actual, open_commitment)
    margin = q2(current_contract_amount - eac)
    rate = _ratio(margin, current_contract_amount)
    completeness = {
        "has_effective_budget": has_effective_budget,
        "has_contract": current_contract_amount > ZERO,
        "has_commitments": (metrics["commitment_amount"] > ZERO)
        or (metrics["pending_commitment_amount"] > ZERO),
        "has_actual_cost": actual > ZERO,
        "has_legacy_manual_cost": metrics["legacy_manual_actual_amount"] > ZERO,
        "progress_data_available": False,
    }
    return {
        "current_contract_amount": current_contract_amount,
        "budget_amount": metrics["budget_amount"],
        "commitment_amount": metrics["commitment_amount"],
        "actual_amount": actual,
        "open_commitment_amount": open_commitment,
        "eac": eac,
        "forecast_gross_margin": margin,
        "forecast_gross_margin_rate": rate,
        "registered_gross_margin": margin,
        "basis": EAC_BASIS,
        "assumptions": [
            "EAC = max(actual_amount + open_commitment_amount, actual_amount)",
            "forecast_gross_margin = current_contract_amount - EAC（管理预测口径，非会计利润）",
            "current_contract_amount 为当前有效合同额，不是已确认收入",
            "actual_amount = business_actual_amount + legacy_manual_actual_amount",
        ],
        "data_completeness": completeness,
        "metric_note": FORECAST_METRIC_NOTE,
    }


# ---------------------------------------------------------------------------
# Project business metrics
# ---------------------------------------------------------------------------


def get_project_business_metrics(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    """Project-level unified metrics (四区 + 合同 + EAC + 资金摘要)."""
    from app.modules.contracts.models import Contract
    from app.modules.project.models import Project

    project = session.execute(
        select(Project).where(
            Project.id == project_id, Project.tenant_id == tenant_id, Project.deleted_at.is_(None)
        )
    ).scalar_one_or_none()
    if project is None:
        raise NotFoundError("Project not found")

    m = _project_four_quadrant_metrics(
        session, tenant_id, project_id, date_from=date_from, date_to=date_to
    )
    contract_rows = session.execute(
        select(
            func.coalesce(func.sum(Contract.original_amount), 0),
            func.coalesce(func.sum(Contract.current_amount), 0),
            func.count(),
        ).where(
            Contract.tenant_id == tenant_id,
            Contract.project_id == project_id,
            Contract.status == "active",
        )
    ).one()
    original = _q(contract_rows[0])
    current = _q(contract_rows[1])
    has_budget = m["budget_amount"] > ZERO
    forecast = _forecast_from_metrics(m, current, has_effective_budget=has_budget)
    risk_count = 0
    if m["commitment_over_budget"]:
        risk_count += 1
    if m["actual_over_budget"]:
        risk_count += 1
    if q2(Decimal(forecast["eac"])) > q2(Decimal(m["budget_amount"])) and has_budget:
        if not m["actual_over_budget"]:
            risk_count += 1
    if m["unpaid_amount"] > ZERO:
        risk_count += 1
    return {
        "project_id": str(project_id),
        "project_name": project.name,
        "project_status": project.status,
        "currency": "CNY",
        "contract_original_amount": original,
        "contract_change_amount": q2(current - original),
        "current_contract_amount": current,
        "contract_count": int(contract_rows[2]),
        "budget_amount": m["budget_amount"],
        "pending_commitment_amount": m["pending_commitment_amount"],
        "commitment_amount": m["commitment_amount"],
        "fulfilled_commitment_amount": m["fulfilled_commitment_amount"],
        "open_commitment_amount": m["open_commitment_amount"],
        "actual_amount": m["actual_amount"],
        "business_actual_amount": m["business_actual_amount"],
        "legacy_manual_actual_amount": m["legacy_manual_actual_amount"],
        "paid_amount": m["paid_amount"],
        "payable_total_amount": m["payable_total_amount"],
        "unpaid_amount": m["unpaid_amount"],
        "payable_unpaid_amount": m["payable_unpaid_amount"],
        "applied_payment_amount": m["applied_payment_amount"],
        "approved_payment_amount": m["approved_payment_amount"],
        "approved_unpaid_amount": m["approved_unpaid_amount"],
        "reversal_amount": m["reversal_amount"],
        "budget_remaining": m["budget_remaining"],
        "budget_commitment_remaining": q2(
            Decimal(m["budget_amount"]) - Decimal(m["commitment_amount"])
        ),
        "commitment_over_budget": m["commitment_over_budget"],
        "actual_over_budget": m["actual_over_budget"],
        "eac": forecast["eac"],
        "forecast_gross_margin": forecast["forecast_gross_margin"],
        "forecast_gross_margin_rate": forecast["forecast_gross_margin_rate"],
        "registered_gross_margin": q2(current - m["actual_amount"]),
        "confirmed_cost": m["actual_amount"],
        "unconfirmed_cost": ZERO,
        "risk_count": risk_count,
        "basis": EAC_BASIS,
        "data_completeness": forecast["data_completeness"],
        "metric_note": METRIC_NOTE,
        "forecast_metric_note": FORECAST_METRIC_NOTE,
    }


def _jsonify(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: _jsonify(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_jsonify(v) for v in value]
    if isinstance(value, (uuid.UUID,)):
        return str(value)
    return value


def get_project_profit_forecast(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> dict[str, Any]:
    metrics = get_project_business_metrics(session, tenant_id, project_id)
    return {
        "project_id": str(project_id),
        "current_contract_amount": metrics["current_contract_amount"],
        "budget_amount": metrics["budget_amount"],
        "commitment_amount": metrics["commitment_amount"],
        "actual_amount": metrics["actual_amount"],
        "open_commitment_amount": metrics["open_commitment_amount"],
        "eac": metrics["eac"],
        "forecast_gross_margin": metrics["forecast_gross_margin"],
        "forecast_gross_margin_rate": metrics["forecast_gross_margin_rate"],
        "basis": EAC_BASIS,
        "assumptions": [
            "EAC = max(actual_amount + open_commitment_amount, actual_amount)",
            "forecast_gross_margin = current_contract_amount - EAC（管理预测口径，非会计利润）",
            "current_contract_amount 为当前有效合同额，不是已确认收入",
            "actual_amount = business_actual_amount + legacy_manual_actual_amount",
        ],
        "data_completeness": metrics["data_completeness"],
        "metric_note": FORECAST_METRIC_NOTE,
    }


# ---------------------------------------------------------------------------
# Enterprise business metrics (batch aggregation)
# ---------------------------------------------------------------------------


def get_enterprise_business_metrics(
    session: Session,
    principal: Any,
    *,
    project_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    """Enterprise-level metrics with batch SQL aggregation and permission scope."""
    from app.modules.contracts.access import accessible_project_ids
    from app.modules.project.models import Project

    tenant_id = principal.tenant_id
    raw_allowed = accessible_project_ids(session, principal, "business.read")
    is_tenant_scope = raw_allowed is None
    allowed = (
        visible_project_ids(session, principal, "business.read", project_id)
        if project_id is not None
        else raw_allowed
    )
    conditions: list[Any] = [Project.tenant_id == tenant_id, Project.deleted_at.is_(None)]
    if allowed is not None:
        conditions.append(Project.id.in_(allowed))
    if project_id is not None:
        conditions.append(Project.id == project_id)
    projects = list(
        session.execute(
            select(Project)
            .where(*conditions)
            .order_by(Project.created_at.desc(), Project.id.desc())
        )
        .scalars()
        .all()
    )
    project_ids = [p.id for p in projects]

    budgets = _batch_budget(session, tenant_id, project_ids)
    commitments = _batch_commitment(session, tenant_id, project_ids)
    actuals = _batch_actual(session, tenant_id, project_ids, date_from=date_from, date_to=date_to)
    pending = _batch_pending_commitment(session, tenant_id, project_ids)
    payables = _batch_payables(session, tenant_id, project_ids)
    contracts = _batch_contracts(
        session, tenant_id, project_ids, date_from=date_from, date_to=date_to
    )

    rows: list[dict[str, Any]] = []
    totals: dict[str, Decimal] = {
        key: ZERO
        for key in (
            "contract_original",
            "contract_current",
            "contract_change",
            "planned_receipt",
            "received",
            "outstanding",
            "budget_amount",
            "commitment_amount",
            "fulfilled_commitment_amount",
            "open_commitment_amount",
            "pending_commitment_amount",
            "actual_amount",
            "business_actual_amount",
            "legacy_manual_actual_amount",
            "paid_amount",
            "unpaid_amount",
            "eac",
            "forecast_gross_margin",
            "registered_gross_margin",
            "unconfirmed_amount",
        )
    }
    cost_risk_projects = 0
    high_risk_projects = 0
    total_risk_count = 0
    status_counts = {"active": 0, "completed": 0, "suspended": 0}

    for p in projects:
        pid = p.id
        c = contracts.get(pid, {})
        original = _q(c.get("original", ZERO))
        current = _q(c.get("current", ZERO))
        received = _q(c.get("received", ZERO))
        planned = _q(c.get("planned", ZERO))
        outstanding = q2(current - received)
        budget = _q(budgets.get(pid, ZERO))
        cm = commitments.get(pid, {"commitment": ZERO, "fulfilled": ZERO, "open": ZERO})
        commitment = q2(cm["commitment"])
        fulfilled = q2(cm["fulfilled"])
        open_commitment = q2(cm["open"])
        act = actuals.get(pid, {"business": ZERO, "legacy": ZERO, "legacy_unconfirmed": ZERO})
        business_actual = q2(act["business"])
        legacy_actual = q2(act["legacy"])
        legacy_unconfirmed = q2(act.get("legacy_unconfirmed", ZERO))
        actual = q2(business_actual + legacy_actual)
        pb = payables.get(pid, {})
        total_payable = q2(pb.get("total_payable", ZERO))
        paid = q2(pb.get("paid", ZERO))
        unpaid = q2(total_payable - paid)
        pending_commit = q2(pending.get(pid, ZERO))
        eac = compute_eac(actual, open_commitment)
        forecast_margin = q2(current - eac)
        registered_margin = q2(current - actual)
        commitment_over = budget > ZERO and commitment > budget
        actual_over = budget > ZERO and actual > budget
        eac_over = budget > ZERO and eac > budget
        risk_count = 0
        if commitment_over:
            risk_count += 1
        if actual_over:
            risk_count += 1
        if eac_over and not actual_over:
            risk_count += 1
        if unpaid > ZERO:
            risk_count += 1
        if p.status == "active" and not c.get("count"):
            risk_count += 1
        has_cost_risk = commitment_over or actual_over or eac_over
        if has_cost_risk:
            cost_risk_projects += 1
        if has_cost_risk and risk_count >= 2:
            high_risk_projects += 1
        total_risk_count += risk_count
        if p.status in status_counts:
            status_counts[p.status] += 1

        rows.append(
            {
                "id": pid,
                "code": p.code,
                "name": p.name,
                "status": p.status,
                "project_manager_id": p.project_manager_id,
                "contract_original_amount": original,
                "contract_change_amount": q2(current - original),
                "current_contract_amount": current,
                "planned_receipt_amount": planned,
                "received_amount": received,
                "outstanding_amount": outstanding,
                "budget_amount": budget,
                "commitment_amount": commitment,
                "fulfilled_commitment_amount": fulfilled,
                "open_commitment_amount": open_commitment,
                "pending_commitment_amount": pending_commit,
                "actual_amount": actual,
                "business_actual_amount": business_actual,
                "legacy_manual_actual_amount": legacy_actual,
                "paid_amount": paid,
                "payable_total_amount": total_payable,
                "unpaid_amount": unpaid,
                "budget_remaining": q2(budget - actual),
                "commitment_variance": q2(budget - commitment),
                "actual_variance": q2(budget - actual),
                "commitment_over_budget": commitment_over,
                "actual_over_budget": actual_over,
                "eac": eac,
                "forecast_gross_margin": forecast_margin,
                "registered_gross_margin": registered_margin,
                "confirmed_cost": actual,
                "unconfirmed_cost": legacy_unconfirmed,
                "risk_count": risk_count,
                "risk_status": "risk" if risk_count else "normal",
                "cost_risk": has_cost_risk,
            }
        )
        totals["contract_original"] = q2(totals["contract_original"] + original)
        totals["contract_current"] = q2(totals["contract_current"] + current)
        totals["contract_change"] = q2(totals["contract_change"] + q2(current - original))
        totals["planned_receipt"] = q2(totals["planned_receipt"] + planned)
        totals["received"] = q2(totals["received"] + received)
        totals["outstanding"] = q2(totals["outstanding"] + outstanding)
        totals["budget_amount"] = q2(totals["budget_amount"] + budget)
        totals["commitment_amount"] = q2(totals["commitment_amount"] + commitment)
        totals["fulfilled_commitment_amount"] = q2(
            totals["fulfilled_commitment_amount"] + fulfilled
        )
        totals["open_commitment_amount"] = q2(totals["open_commitment_amount"] + open_commitment)
        totals["pending_commitment_amount"] = q2(
            totals["pending_commitment_amount"] + pending_commit
        )
        totals["actual_amount"] = q2(totals["actual_amount"] + actual)
        totals["business_actual_amount"] = q2(totals["business_actual_amount"] + business_actual)
        totals["legacy_manual_actual_amount"] = q2(
            totals["legacy_manual_actual_amount"] + legacy_actual
        )
        totals["paid_amount"] = q2(totals["paid_amount"] + paid)
        totals["unpaid_amount"] = q2(totals["unpaid_amount"] + unpaid)
        totals["eac"] = q2(totals["eac"] + eac)
        totals["forecast_gross_margin"] = q2(totals["forecast_gross_margin"] + forecast_margin)
        totals["registered_gross_margin"] = q2(
            totals["registered_gross_margin"] + registered_margin
        )
        totals["unconfirmed_amount"] = q2(totals["unconfirmed_amount"] + legacy_unconfirmed)

    overview = {
        "total_projects": len(projects),
        "active_projects": status_counts["active"],
        "completed_projects": status_counts["completed"],
        "suspended_projects": status_counts["suspended"],
        "contract_original_amount": totals["contract_original"],
        "contract_change_amount": totals["contract_change"],
        "contract_current_amount": totals["contract_current"],
        "planned_receipt_amount": totals["planned_receipt"],
        "received_amount": totals["received"],
        "outstanding_amount": totals["outstanding"],
        "budget_amount": totals["budget_amount"],
        "commitment_amount": totals["commitment_amount"],
        "fulfilled_commitment_amount": totals["fulfilled_commitment_amount"],
        "open_commitment_amount": totals["open_commitment_amount"],
        "pending_commitment_amount": totals["pending_commitment_amount"],
        "actual_cost_amount": totals["actual_amount"],
        "actual_amount": totals["actual_amount"],
        "business_actual_amount": totals["business_actual_amount"],
        "legacy_manual_actual_amount": totals["legacy_manual_actual_amount"],
        "paid_amount": totals["paid_amount"],
        "unpaid_amount": totals["unpaid_amount"],
        "payable_unpaid_amount": totals["unpaid_amount"],
        "eac": totals["eac"],
        "forecast_gross_margin": totals["forecast_gross_margin"],
        "registered_gross_margin": totals["registered_gross_margin"],
        "confirmed_cost_amount": totals["actual_amount"],
        "unconfirmed_cost_amount": totals["unconfirmed_amount"],
        "budget_variance": q2(totals["budget_amount"] - totals["actual_amount"]),
        "risk_count": total_risk_count,
        "cost_risk_project_count": cost_risk_projects,
        "high_risk_project_count": high_risk_projects,
        "scope": "tenant" if is_tenant_scope else "projects",
        "date_from": date_from,
        "date_to": date_to,
        "project_id": project_id,
        "currency": "CNY",
        "metric_note": METRIC_NOTE,
        "forecast_metric_note": FORECAST_METRIC_NOTE,
    }
    return {"overview": overview, "projects": rows}


def get_enterprise_overview(
    session: Session,
    principal: Any,
    *,
    project_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    data = get_enterprise_business_metrics(
        session, principal, project_id=project_id, date_from=date_from, date_to=date_to
    )
    overview = dict(data["overview"])
    overview["as_of"] = _today_utc()
    result: dict[str, Any] = _jsonify(overview)
    return result


def get_enterprise_projects(
    session: Session,
    principal: Any,
    *,
    page: int = 1,
    page_size: int = 20,
    status_filter: str | None = None,
    project_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    from app.modules.identity.models import User

    data = get_enterprise_business_metrics(
        session, principal, project_id=project_id, date_from=date_from, date_to=date_to
    )
    rows = data["projects"]
    if status_filter:
        rows = [r for r in rows if r["status"] == status_filter]
    total = len(rows)
    start = (page - 1) * page_size
    page_rows = rows[start : start + page_size]
    manager_ids = [r["project_manager_id"] for r in page_rows if r["project_manager_id"]]
    names: dict[uuid.UUID, str] = {}
    if manager_ids:
        names = {
            row[0]: row[1]
            for row in session.execute(
                select(User.id, User.full_name).where(User.id.in_(manager_ids))
            ).all()
        }
    items = []
    for r in page_rows:
        item = dict(r)
        item["project_manager_name"] = (
            names.get(item["project_manager_id"]) if item["project_manager_id"] else None
        )
        items.append(_jsonify(item))
    return {"items": items, "page": page, "page_size": page_size, "total": total}


def get_enterprise_cost_ranking(
    session: Session,
    principal: Any,
    *,
    metric: str = "variance",
    limit: int = 10,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[dict[str, Any]]:
    if metric not in (
        "variance",
        "actual_over_budget",
        "commitment_over_budget",
        "eac_over_budget",
    ):
        raise ValidationError(
            "metric must be variance|actual_over_budget|commitment_over_budget|eac_over_budget",
            code="invalid_metric",
        )
    data = get_enterprise_business_metrics(session, principal, date_from=date_from, date_to=date_to)
    rows = data["projects"]

    def sort_key(r: dict[str, Any]) -> tuple[int, Decimal, str]:
        budget = r["budget_amount"]
        actual = r["actual_amount"]
        commitment = r["commitment_amount"]
        eac = r["eac"]
        if metric == "variance":
            value = q2(actual - budget)
        elif metric == "actual_over_budget":
            value = q2(actual - budget) if r["actual_over_budget"] else ZERO
        elif metric == "commitment_over_budget":
            value = q2(commitment - budget) if r["commitment_over_budget"] else ZERO
        else:
            value = q2(eac - budget) if budget > ZERO and eac > budget else ZERO
        return (-int(value * 100), -value, str(r["id"]))

    ranked = sorted(rows, key=sort_key)[: max(1, min(limit, 100))]
    out = []
    for r in ranked:
        budget = r["budget_amount"]
        actual = r["actual_amount"]
        commitment = r["commitment_amount"]
        eac = r["eac"]
        if metric == "variance":
            value = q2(actual - budget)
        elif metric == "actual_over_budget":
            value = q2(actual - budget) if r["actual_over_budget"] else ZERO
        elif metric == "commitment_over_budget":
            value = q2(commitment - budget) if r["commitment_over_budget"] else ZERO
        else:
            value = q2(eac - budget) if budget > ZERO and eac > budget else ZERO
        out.append(
            _jsonify(
                {
                    "project_id": r["id"],
                    "code": r["code"],
                    "name": r["name"],
                    "metric": metric,
                    "value": value,
                    "budget_amount": budget,
                    "commitment_amount": commitment,
                    "actual_amount": actual,
                    "eac": eac,
                    "over_budget": r["commitment_over_budget"]
                    or r["actual_over_budget"]
                    or (budget > ZERO and eac > budget),
                }
            )
        )
    return out


# ---------------------------------------------------------------------------
# Project cost trend
# ---------------------------------------------------------------------------


def get_project_cost_trend(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    granularity: str = "month",
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    from sqlalchemy import text as sql_text

    from app.modules.cost.models import CostEntry, ProjectCostRecord

    if granularity not in ("month", "week"):
        raise ValidationError("granularity must be month or week", code="invalid_granularity")
    fmt = "YYYY-MM" if granularity == "month" else 'IYYY-"W"IW'
    bucket = func.to_char(CostEntry.occurred_at, fmt)
    conditions: list[Any] = [CostEntry.tenant_id == tenant_id, CostEntry.project_id == project_id]
    if date_from:
        conditions.append(CostEntry.occurred_at >= date_from)
    if date_to:
        conditions.append(CostEntry.occurred_at <= date_to)
    signed = case((CostEntry.entry_type == "actual", CostEntry.amount), else_=-CostEntry.amount)
    entry_rows = session.execute(
        select(bucket, func.coalesce(func.sum(signed), 0))
        .where(*conditions)
        .group_by(bucket)
        .order_by(bucket)
    ).all()
    # legacy manual costs carry no business occurrence source other than
    # occurred_at date entered by the user; emitted separately and flagged.
    legacy_bucket = func.to_char(ProjectCostRecord.occurred_at, fmt)
    legacy_conditions: list[Any] = [
        ProjectCostRecord.tenant_id == tenant_id,
        ProjectCostRecord.project_id == project_id,
        ProjectCostRecord.status == "confirmed",
    ]
    if date_from:
        legacy_conditions.append(ProjectCostRecord.occurred_at >= date_from)
    if date_to:
        legacy_conditions.append(ProjectCostRecord.occurred_at <= date_to)
    legacy_rows = session.execute(
        select(legacy_bucket, func.coalesce(func.sum(ProjectCostRecord.amount), 0))
        .where(*legacy_conditions)
        .group_by(legacy_bucket)
        .order_by(legacy_bucket)
    ).all()
    legacy_map = {row[0]: _q(row[1]) for row in legacy_rows}
    entry_map = {row[0]: _q(row[1]) for row in entry_rows}
    periods = sorted(set(entry_map) | set(legacy_map))
    items = []
    prev: Decimal | None = None
    for period in periods:
        business = entry_map.get(period, ZERO)
        legacy = legacy_map.get(period, ZERO)
        total = q2(business + legacy)
        growth = None
        if prev is not None and prev != ZERO:
            growth = str(q2((total - prev) / abs(prev)))
        items.append(
            {
                "period": period,
                "business_actual_amount": str(business),
                "legacy_manual_actual_amount": str(legacy),
                "actual_amount": str(total),
                "growth_rate": growth,
            }
        )
        prev = total
    _ = sql_text
    return {
        "project_id": str(project_id),
        "granularity": granularity,
        "date_from": date_from,
        "date_to": date_to,
        "date_scope": (
            "cost_entries.occurred_at / project_cost_records.occurred_at "
            "(legacy date entered manually, not business occurrence evidence)"
        ),
        "items": items,
    }


# ---------------------------------------------------------------------------
# Project cost variance
# ---------------------------------------------------------------------------


def _variance_row(
    *,
    key: str | None,
    code: str,
    name: str,
    budget: Decimal,
    commitment: Decimal,
    actual: Decimal,
) -> dict[str, Any]:
    budget = q2(budget)
    commitment = q2(commitment)
    actual = q2(actual)
    return {
        "key": key,
        "code": code,
        "name": name,
        "budget_amount": str(budget),
        "commitment_amount": str(commitment),
        "actual_amount": str(actual),
        "budget_vs_commitment": str(q2(budget - commitment)),
        "budget_vs_actual": str(q2(budget - actual)),
        "commitment_vs_actual": str(q2(commitment - actual)),
        "actual_budget_ratio": _ratio(actual, budget),
        "commitment_budget_ratio": _ratio(commitment, budget),
        "over_budget": (budget > ZERO and actual > budget)
        or (budget > ZERO and commitment > budget),
        "actual_over_budget": budget > ZERO and actual > budget,
        "commitment_over_budget": budget > ZERO and commitment > budget,
    }


def get_project_cost_variance(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    dimension: str = "project",
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    from app.modules.cost.models import CostEntry, ProjectCostRecord

    if dimension not in ("project", "category", "wbs", "source"):
        raise ValidationError(
            "dimension must be project|category|wbs|source", code="invalid_dimension"
        )
    if dimension == "project":
        m = _project_four_quadrant_metrics(
            session, tenant_id, project_id, date_from=date_from, date_to=date_to
        )
        summary = _variance_row(
            key=str(project_id),
            code="PROJECT",
            name="项目合计",
            budget=Decimal(m["budget_amount"]),
            commitment=Decimal(m["commitment_amount"]),
            actual=Decimal(m["actual_amount"]),
        )
        return {
            "project_id": str(project_id),
            "dimension": "project",
            "date_from": date_from,
            "date_to": date_to,
            "summary": summary,
            "rows": [summary],
        }
    if dimension == "category":
        data = quadrants.four_quadrants(
            session,
            tenant_id,
            project_id,
            date_from=date_from,
            date_to=date_to,
            group_by="category",
        )
        rows = []
        tb = tc = ta = ZERO
        for r in data["by_category"]:
            b = _q(r["budget_amount"])
            c = _q(r["commitment_amount"])
            a = _q(r["actual_amount"])
            tb = q2(tb + b)
            tc = q2(tc + c)
            ta = q2(ta + a)
            rows.append(
                _variance_row(
                    key=str(r["cost_category_id"]),
                    code=r["code"],
                    name=r["name"],
                    budget=b,
                    commitment=c,
                    actual=a,
                )
            )
        summary = _variance_row(
            key=str(project_id),
            code="PROJECT",
            name="项目合计",
            budget=tb,
            commitment=tc,
            actual=ta,
        )
        return {
            "project_id": str(project_id),
            "dimension": "category",
            "date_from": date_from,
            "date_to": date_to,
            "summary": summary,
            "rows": rows,
        }
    if dimension == "wbs":
        data = quadrants.four_quadrants(
            session, tenant_id, project_id, date_from=date_from, date_to=date_to, group_by="wbs"
        )
        rows = []
        tb = tc = ta = ZERO
        for r in data["by_wbs"]:
            b = _q(r["budget_amount"])
            c = _q(r["commitment_amount"])
            a = _q(r["actual_amount"])
            tb = q2(tb + b)
            tc = q2(tc + c)
            ta = q2(ta + a)
            rows.append(
                _variance_row(
                    key=str(r["wbs_node_id"]) if r["wbs_node_id"] else None,
                    code=r["code"],
                    name=r["name"],
                    budget=b,
                    commitment=c,
                    actual=a,
                )
            )
        summary = _variance_row(
            key=str(project_id),
            code="PROJECT",
            name="项目合计",
            budget=tb,
            commitment=tc,
            actual=ta,
        )
        return {
            "project_id": str(project_id),
            "dimension": "wbs",
            "date_from": date_from,
            "date_to": date_to,
            "summary": summary,
            "rows": rows,
        }
    # source: actual by cost_entries.source_domain + legacy_manual separately;
    # commitment is attributed to its source_domain as well.
    from app.modules.cost.models import CostCommitment

    entry_conditions: list[Any] = [
        CostEntry.tenant_id == tenant_id,
        CostEntry.project_id == project_id,
    ]
    if date_from:
        entry_conditions.append(CostEntry.occurred_at >= date_from)
    if date_to:
        entry_conditions.append(CostEntry.occurred_at <= date_to)
    signed = case((CostEntry.entry_type == "actual", CostEntry.amount), else_=-CostEntry.amount)
    actual_by_source = {
        row[0]: _q(row[1])
        for row in session.execute(
            select(CostEntry.source_domain, func.coalesce(func.sum(signed), 0))
            .where(*entry_conditions)
            .group_by(CostEntry.source_domain)
        ).all()
    }
    commitment_by_source = {
        row[0]: _q(row[1])
        for row in session.execute(
            select(
                CostCommitment.source_domain,
                func.coalesce(func.sum(CostCommitment.commitment_amount), 0),
            )
            .where(
                CostCommitment.tenant_id == tenant_id,
                CostCommitment.project_id == project_id,
                CostCommitment.status.in_(("active", "closed")),
            )
            .group_by(CostCommitment.source_domain)
        ).all()
    }
    legacy_conditions: list[Any] = [
        ProjectCostRecord.tenant_id == tenant_id,
        ProjectCostRecord.project_id == project_id,
        ProjectCostRecord.status == "confirmed",
    ]
    if date_from:
        legacy_conditions.append(ProjectCostRecord.occurred_at >= date_from)
    if date_to:
        legacy_conditions.append(ProjectCostRecord.occurred_at <= date_to)
    legacy_total = _q(
        session.execute(
            select(func.coalesce(func.sum(ProjectCostRecord.amount), 0)).where(*legacy_conditions)
        ).scalar_one()
    )
    keys = sorted(set(actual_by_source) | set(commitment_by_source))
    # Budget is not stored by source domain; the project budget total is shown
    # only on the summary row, source rows carry commitment vs actual variance.
    rows = []
    for source in keys:
        rows.append(
            _variance_row(
                key=source,
                code=source,
                name=source,
                budget=ZERO,
                commitment=commitment_by_source.get(source, ZERO),
                actual=actual_by_source.get(source, ZERO),
            )
        )
    if legacy_total != ZERO:
        rows.append(
            _variance_row(
                key="legacy_manual",
                code="legacy_manual",
                name="历史手工成本",
                budget=ZERO,
                commitment=ZERO,
                actual=legacy_total,
            )
        )
    m = _project_four_quadrant_metrics(
        session, tenant_id, project_id, date_from=date_from, date_to=date_to
    )
    summary = _variance_row(
        key=str(project_id),
        code="PROJECT",
        name="项目合计",
        budget=Decimal(m["budget_amount"]),
        commitment=Decimal(m["commitment_amount"]),
        actual=Decimal(m["actual_amount"]),
    )
    return {
        "project_id": str(project_id),
        "dimension": "source",
        "date_from": date_from,
        "date_to": date_to,
        "note": (
            "source 维度预算按项目合计展示；分来源行不含预算科目分摊"
            "（budget_amount=0 时比例字段为 null）"
        ),
        "summary": summary,
        "rows": rows,
    }


# ---------------------------------------------------------------------------
# Cash planning (ADR-003)
# ---------------------------------------------------------------------------


def _aging_bucket(days: int) -> str:
    if days <= 0:
        return "未到期"
    if days <= 30:
        return "逾期1-30天"
    if days <= 60:
        return "逾期31-60天"
    if days <= 90:
        return "逾期61-90天"
    return "逾期90天以上"


def get_project_cash_overview(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, *, as_of: date | None = None
) -> dict[str, Any]:
    as_of_date = as_of or _today_utc()
    aging = get_project_cash_aging(
        session, tenant_id, project_id, as_of=as_of_date, group_by="none"
    )
    forecast = get_project_cash_forecast(session, tenant_id, project_id, as_of=as_of_date)
    m = _project_four_quadrant_metrics(session, tenant_id, project_id)
    return {
        "project_id": str(project_id),
        "as_of": as_of_date,
        "actual_payable_unpaid": str(m["unpaid_amount"]),
        "overdue_payable_amount": aging["overdue_total"],
        "due_now_amount": aging["due_now_amount"],
        "approved_unpaid_amount": str(m["approved_unpaid_amount"]),
        "pending_application_amount": str(m["applied_payment_amount"]),
        "open_commitment_amount": str(m["open_commitment_amount"]),
        "paid_amount": str(m["paid_amount"]),
        "reversal_amount": str(m["reversal_amount"]),
        "aging_buckets": aging["buckets"],
        "horizons": forecast["horizons"],
        "basis": "mixed",
        "assumption": forecast["assumption"],
        "data_completeness": forecast["data_completeness"],
        "note": (
            "实际应付/已批准未付/申请中/未履约承诺为不同口径，不得简单相加；"
            "实际应付与预计付款为资金需求基数（同一应付只计一次）"
        ),
    }


def get_project_cash_aging(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    as_of: date | None = None,
    group_by: str = "none",
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    from app.modules.payables.models import AccountPayable, PayableItem

    if group_by not in ("none", "partner", "cost_type", "source_domain"):
        raise ValidationError(
            "group_by must be none|partner|cost_type|source_domain", code="invalid_group_by"
        )
    as_of_date = as_of or _today_utc()
    rows = session.execute(
        select(PayableItem, AccountPayable)
        .join(AccountPayable, AccountPayable.id == PayableItem.payable_id)
        .where(
            AccountPayable.tenant_id == tenant_id,
            AccountPayable.project_id == project_id,
            AccountPayable.status != "cancelled",
            PayableItem.status != "cancelled",
        )
        .order_by(PayableItem.due_date.asc(), PayableItem.id.asc())
    ).all()
    buckets = {label: ZERO for label in AGING_BUCKETS}
    overdue_total = ZERO
    due_now_amount = ZERO
    items: list[dict[str, Any]] = []
    groups: dict[str, dict[str, Any]] = {}
    for item, payable in rows:
        unpaid = q2(item.amount - item.paid_amount)
        if unpaid <= ZERO:
            continue
        days = (as_of_date - item.due_date).days
        label = _aging_bucket(days)
        buckets[label] = q2(buckets[label] + unpaid)
        if days > 0:
            overdue_total = q2(overdue_total + unpaid)
        if days <= 30:
            due_now_amount = q2(due_now_amount + unpaid)
        if group_by == "partner":
            gkey = str(payable.counterparty_id)
            gname = gkey
        elif group_by == "cost_type":
            gkey = str(payable.cost_category_id) if payable.cost_category_id else "UNCLASSIFIED"
            gname = gkey
        elif group_by == "source_domain":
            gkey = payable.source_domain or "unknown"
            gname = gkey
        else:
            gkey = None
            gname = None
        if gkey is not None:
            g = groups.setdefault(
                gkey,
                {
                    "group_key": gkey,
                    "group_name": gname,
                    "buckets": {lb: ZERO for lb in AGING_BUCKETS},
                    "total_unpaid": ZERO,
                    "overdue_total": ZERO,
                },
            )
            g["buckets"][label] = q2(g["buckets"][label] + unpaid)
            g["total_unpaid"] = q2(g["total_unpaid"] + unpaid)
            if days > 0:
                g["overdue_total"] = q2(g["overdue_total"] + unpaid)
        items.append(
            {
                "payable_item_id": str(item.id),
                "payable_id": str(payable.id),
                "payable_no": payable.payable_no,
                "source_domain": payable.source_domain,
                "source_id": str(payable.source_id) if payable.source_id else None,
                "source_document_no": payable.source_document_no,
                "counterparty_id": str(payable.counterparty_id),
                "cost_category_id": str(payable.cost_category_id)
                if payable.cost_category_id
                else None,
                "due_date": item.due_date,
                "days_overdue": max(days, 0),
                "bucket": label,
                "amount": str(q2(item.amount)),
                "paid_amount": str(q2(item.paid_amount)),
                "unpaid_amount": str(unpaid),
            }
        )
    total_unpaid = q2(sum(buckets.values(), ZERO))
    start = (page - 1) * page_size
    paged_items = items[start : start + page_size]
    by_group = []
    for g in groups.values():
        g2 = dict(g)
        g2["buckets"] = [{"label": lb, "amount": str(g["buckets"][lb])} for lb in AGING_BUCKETS]
        g2["total_unpaid"] = str(g["total_unpaid"])
        g2["overdue_total"] = str(g["overdue_total"])
        by_group.append(g2)
    by_group.sort(key=lambda x: Decimal(x["total_unpaid"]), reverse=True)
    return {
        "project_id": str(project_id),
        "as_of": as_of_date,
        "group_by": group_by,
        "buckets": [{"label": lb, "amount": str(buckets[lb])} for lb in AGING_BUCKETS],
        "by_group": by_group,
        "total_unpaid": str(total_unpaid),
        "overdue_total": str(overdue_total),
        "due_now_amount": str(due_now_amount),
        "approved_unpaid_amount": None,
        "items": paged_items,
        "page": page,
        "page_size": page_size,
        "total": len(items),
        "basis": "actual_payable",
    }


def get_project_cash_forecast(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    as_of: date | None = None,
    horizons: tuple[int, ...] = DEFAULT_CASH_FORECAST_DAYS,
) -> dict[str, Any]:
    from app.modules.cost.models import CostCommitment
    from app.modules.payables.models import (
        AccountPayable,
        PayableItem,
        PaymentApplication,
        PaymentApplicationItem,
    )

    as_of_date = as_of or _today_utc()
    # approved amounts per payable_item (decides acceleration bucket only)
    approved_by_item: dict[uuid.UUID, Decimal] = {}
    for item_id, amount in session.execute(
        select(
            PaymentApplicationItem.payable_item_id,
            func.coalesce(func.sum(PaymentApplicationItem.approved_amount), 0),
        )
        .join(PaymentApplication, PaymentApplication.id == PaymentApplicationItem.application_id)
        .where(
            PaymentApplication.tenant_id == tenant_id,
            PaymentApplication.project_id == project_id,
            PaymentApplication.status == "approved",
        )
        .group_by(PaymentApplicationItem.payable_item_id)
    ).all():
        approved_by_item[item_id] = _q(amount)
    pending_app_total = ZERO
    for amount in session.execute(
        select(PaymentApplication.total_applied_amount).where(
            PaymentApplication.tenant_id == tenant_id,
            PaymentApplication.project_id == project_id,
            PaymentApplication.status.in_(("draft", "submitted")),
        )
    ).scalars():
        pending_app_total = q2(pending_app_total + _q(amount))

    rows = session.execute(
        select(PayableItem, AccountPayable)
        .join(AccountPayable, AccountPayable.id == PayableItem.payable_id)
        .where(
            AccountPayable.tenant_id == tenant_id,
            AccountPayable.project_id == project_id,
            AccountPayable.status != "cancelled",
            PayableItem.status != "cancelled",
        )
    ).all()
    # Each payable item counted exactly once: amount = unpaid balance.
    # If an approved application covers part of the item, that part is
    # considered payable immediately (bucket day 0); the rest follows due_date.
    payable_events: list[
        tuple[int, Decimal, str]
    ] = []  # (day_offset clamped >=0; negative = overdue -> 0)
    overdue_amount = ZERO
    approved_unpaid_portion = ZERO
    _ = horizons
    for item, _payable in rows:
        unpaid = q2(item.amount - item.paid_amount)
        if unpaid <= ZERO:
            continue
        approved = min(approved_by_item.get(item.id, ZERO), unpaid)
        remaining = q2(unpaid - approved)
        if approved > ZERO:
            approved_unpaid_portion = q2(approved_unpaid_portion + approved)
            payable_events.append((0, approved, "approved_payment"))
        if remaining > ZERO:
            day = (item.due_date - as_of_date).days
            if day < 0:
                overdue_amount = q2(overdue_amount + remaining)
                day = 0
            payable_events.append((day, remaining, "actual_payable"))

    # open commitment forecast: unfulfilled commitment amounts not yet payable.
    open_by_commitment = session.execute(
        select(
            CostCommitment.source_domain,
            func.coalesce(
                func.sum(CostCommitment.commitment_amount - CostCommitment.fulfilled_amount), 0
            ),
        )
        .where(
            CostCommitment.tenant_id == tenant_id,
            CostCommitment.project_id == project_id,
        )
        .group_by(CostCommitment.source_domain)
    ).all()
    open_commitment_total = ZERO
    open_rows: list[dict[str, Any]] = []
    for domain, amount in open_by_commitment:
        v = _q(amount)
        if v <= ZERO:
            continue
        open_commitment_total = q2(open_commitment_total + v)
        open_rows.append({"source_domain": domain, "open_commitment_amount": str(v)})

    # assumption: open commitment converts to cash outflow evenly across the
    # forecast window (90 days) starting at day 0.
    window = FORECAST_OPEN_COMMITMENT_WINDOW_DAYS
    per_day = q2(open_commitment_total / Decimal(window)) if open_commitment_total > ZERO else ZERO
    remainder = (
        q2(open_commitment_total - q2(per_day * window)) if open_commitment_total > ZERO else ZERO
    )

    def sum_until(limit: int) -> Decimal:
        total = ZERO
        for day, amount, _basis in payable_events:
            if day <= limit:
                total = q2(total + amount)
        days_count = min(limit + 1, window) if open_commitment_total > ZERO else 0
        if days_count > 0:
            total = q2(total + q2(per_day * days_count))
            if limit + 1 >= window:
                total = q2(total + remainder)
        return total

    def segment(prev_limit: int, limit: int) -> dict[str, str]:
        total_prev = sum_until(prev_limit) if prev_limit >= 0 else ZERO
        total_now = sum_until(limit)
        return {
            "forecast_amount": str(q2(total_now - total_prev)),
        }

    horizon_rows = []
    prev = -1
    for h in sorted(horizons):
        total_at = sum_until(h)
        due_payables_at = ZERO
        approved_at = ZERO
        for day, amount, basis in payable_events:
            if day <= h:
                if basis == "approved_payment":
                    approved_at = q2(approved_at + amount)
                else:
                    due_payables_at = q2(due_payables_at + amount)
        days_count = min(h + 1, window) if open_commitment_total > ZERO else 0
        fc_at = q2(per_day * days_count)
        if open_commitment_total > ZERO and h + 1 >= window:
            fc_at = q2(fc_at + remainder)
        seg = segment(prev, h)
        horizon_rows.append(
            {
                "days": h,
                "due_now": str(due_payables_at),
                "approved_unpaid": str(approved_at),
                "forecast": str(fc_at),
                "total": str(total_at),
                "segment_forecast_amount": seg["forecast_amount"],
                "basis": ["actual_payable", "approved_payment", "forecast_payment"],
            }
        )
        prev = h
    completeness = {
        "has_payables": bool(payable_events),
        "has_overdue_payable": overdue_amount > ZERO,
        "has_approved_payment": approved_unpaid_portion > ZERO,
        "has_open_commitment": open_commitment_total > ZERO,
        "has_pending_application": pending_app_total > ZERO,
        "has_payable_plan": False,
    }
    return {
        "project_id": str(project_id),
        "as_of": as_of_date,
        "horizons": horizon_rows,
        "actual_payable_unpaid": str(
            q2(
                sum(
                    (amount for _day, amount, basis in payable_events if basis == "actual_payable"),
                    ZERO,
                )
            )
        ),
        "approved_unpaid_amount": str(approved_unpaid_portion),
        "pending_application_amount": str(pending_app_total),
        "overdue_payable_amount": str(overdue_amount),
        "open_commitment_amount": str(open_commitment_total),
        "open_commitment_by_source": open_rows,
        "basis": "actual_payable+approved_payment+forecast_payment",
        "assumption": (
            "同一笔应付款只计入一次：已批准未付部分立即到期"
            "（approved_payment 仅加速落桶，不重复增加总额）；",
            f"未履约承诺按 {window} 天均匀分摊计入预计付款（basis=forecast_payment）。"
            "未批准付款申请仅作为风险展示，不计入预测。无银行余额数据，不计算资金缺口/覆盖率。",
        ),
        "data_completeness": completeness,
        "forecast_window_days": window,
    }


def get_enterprise_cash_pressure_ranking(
    session: Session, principal: Any, *, limit: int = 10, as_of: date | None = None
) -> list[dict[str, Any]]:
    from app.modules.payables.models import AccountPayable, PayableItem

    tenant_id = principal.tenant_id
    allowed = visible_project_ids(session, principal, "business.cashflow.read")
    conditions: list[Any] = [
        AccountPayable.tenant_id == tenant_id,
        AccountPayable.status != "cancelled",
        PayableItem.status != "cancelled",
    ]
    if allowed is not None:
        if not allowed:
            return []
        conditions.append(AccountPayable.project_id.in_(allowed))
    horizon_date = (as_of or _today_utc()) + timedelta(days=30)
    rows = session.execute(
        select(
            AccountPayable.project_id,
            func.coalesce(func.sum(PayableItem.amount - PayableItem.paid_amount), 0),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (PayableItem.due_date <= horizon_date),
                            PayableItem.amount - PayableItem.paid_amount,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (PayableItem.due_date < (as_of or _today_utc())),
                            PayableItem.amount - PayableItem.paid_amount,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
        )
        .join(PayableItem, PayableItem.payable_id == AccountPayable.id)
        .where(*conditions)
        .group_by(AccountPayable.project_id)
    ).all()
    from app.modules.project.models import Project

    names = {
        row[0]: (row[1], row[2])
        for row in session.execute(
            select(Project.id, Project.code, Project.name).where(
                Project.tenant_id == tenant_id, Project.deleted_at.is_(None)
            )
        ).all()
    }
    ranked = []
    for pid, unpaid, due_30, overdue in rows:
        unpaid_d = _q(unpaid)
        if unpaid_d <= ZERO:
            continue
        code, name = names.get(pid, ("", ""))
        ranked.append(
            {
                "project_id": str(pid),
                "code": code,
                "name": name,
                "unpaid_amount": str(unpaid_d),
                "due_30_amount": str(_q(due_30)),
                "overdue_amount": str(_q(overdue)),
            }
        )
    ranked.sort(key=lambda x: Decimal(x["unpaid_amount"]), reverse=True)
    return ranked[: max(1, min(limit, 100))]


# ---------------------------------------------------------------------------
# Change impacts (query-time aggregation of four change domains, ADR-008)
# ---------------------------------------------------------------------------


CHANGE_DOMAINS = ("contract", "purchase_order", "subcontract", "labor_contract")


def _change_sources(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> list[dict[str, Any]]:
    from app.modules.contracts.models import Contract, ContractChange
    from app.modules.labor.models import LaborContract, LaborContractChange
    from app.modules.procurement.models import PurchaseOrder, PurchaseOrderChange
    from app.modules.subcontract.models import Subcontract, SubcontractChange

    out: list[dict[str, Any]] = []
    contract_rows = session.execute(
        select(
            ContractChange, Contract.contract_no, Contract.original_amount, Contract.current_amount
        )
        .join(Contract, Contract.id == ContractChange.contract_id)
        .where(
            ContractChange.tenant_id == tenant_id,
            Contract.tenant_id == tenant_id,
            Contract.project_id == project_id,
        )
    ).all()
    for ch, parent_no, original, current in contract_rows:
        out.append(
            {
                "domain": "contract",
                "change": ch,
                "change_id": ch.id,
                "change_no": ch.change_no,
                "parent_id": ch.contract_id,
                "parent_no": parent_no,
                "original_amount": _q(original),
                "change_amount": _q(ch.amount_delta),
                "effective_amount": _q(current),
                "reason": ch.change_reason,
                "status": ch.status,
                "submitted_by": ch.submitted_by,
                "submitted_at": ch.submitted_at,
                "reviewed_by": ch.reviewed_by,
                "reviewed_at": ch.reviewed_at,
                "effective_at": ch.effective_at,
                "effective_at_source": "effective_at",
                "before_snapshot": None,
                "after_snapshot": None,
                "cost_domain": None,
            }
        )
    po_rows = session.execute(
        select(PurchaseOrderChange, PurchaseOrder.order_no, PurchaseOrder.order_amount)
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderChange.order_id)
        .where(
            PurchaseOrderChange.tenant_id == tenant_id, PurchaseOrderChange.project_id == project_id
        )
    ).all()
    for ch, parent_no, current in po_rows:
        out.append(
            {
                "domain": "purchase_order",
                "change": ch,
                "change_id": ch.id,
                "change_no": ch.change_no,
                "parent_id": ch.order_id,
                "parent_no": parent_no,
                "original_amount": _q(ch.amount_delta),
                "change_amount": _q(ch.amount_delta),
                "effective_amount": _q(current),
                "reason": ch.reason,
                "status": ch.status,
                "submitted_by": ch.submitted_by,
                "submitted_at": ch.submitted_at,
                "reviewed_by": ch.reviewed_by,
                "reviewed_at": ch.reviewed_at,
                "effective_at": ch.effective_at,
                "effective_at_source": "effective_at"
                if ch.effective_at is not None
                else "reviewed_at_fallback",
                "before_snapshot": ch.before_snapshot,
                "after_snapshot": ch.after_snapshot,
                "cost_domain": "purchase_order",
                "parent_ref": ch.order_id,
            }
        )
    sub_rows = session.execute(
        select(
            SubcontractChange,
            Subcontract.subcontract_no,
            Subcontract.subcontract_name,
            Subcontract.contract_amount,
        )
        .join(Subcontract, Subcontract.id == SubcontractChange.subcontract_id)
        .where(SubcontractChange.tenant_id == tenant_id, SubcontractChange.project_id == project_id)
    ).all()
    for ch, parent_no, parent_name, current in sub_rows:
        out.append(
            {
                "domain": "subcontract",
                "change": ch,
                "change_id": ch.id,
                "change_no": ch.change_no,
                "parent_id": ch.subcontract_id,
                "parent_no": parent_no,
                "parent_name": parent_name,
                "original_amount": _q(ch.amount_delta),
                "change_amount": _q(ch.amount_delta),
                "effective_amount": _q(current),
                "reason": ch.reason,
                "status": ch.status,
                "submitted_by": ch.submitted_by,
                "submitted_at": ch.submitted_at,
                "reviewed_by": ch.reviewed_by,
                "reviewed_at": ch.reviewed_at,
                "effective_at": ch.effective_at,
                "effective_at_source": "effective_at"
                if ch.effective_at is not None
                else "reviewed_at_fallback",
                "before_snapshot": ch.before_snapshot,
                "after_snapshot": ch.after_snapshot,
                "cost_domain": "subcontract",
                "parent_ref": ch.subcontract_id,
            }
        )
    lab_rows = session.execute(
        select(
            LaborContractChange,
            LaborContract.labor_contract_no,
            LaborContract.contract_name,
            LaborContract.contract_amount,
        )
        .join(LaborContract, LaborContract.id == LaborContractChange.labor_contract_id)
        .where(
            LaborContractChange.tenant_id == tenant_id, LaborContractChange.project_id == project_id
        )
    ).all()
    for ch, parent_no, parent_name, current in lab_rows:
        out.append(
            {
                "domain": "labor_contract",
                "change": ch,
                "change_id": ch.id,
                "change_no": ch.change_no,
                "parent_id": ch.labor_contract_id,
                "parent_no": parent_no,
                "parent_name": parent_name,
                "original_amount": _q(ch.amount_delta),
                "change_amount": _q(ch.amount_delta),
                "effective_amount": _q(current),
                "reason": ch.reason,
                "status": ch.status,
                "submitted_by": ch.submitted_by,
                "submitted_at": ch.submitted_at,
                "reviewed_by": ch.reviewed_by,
                "reviewed_at": ch.reviewed_at,
                "effective_at": ch.effective_at,
                "effective_at_source": "effective_at"
                if ch.effective_at is not None
                else "reviewed_at_fallback",
                "before_snapshot": ch.before_snapshot,
                "after_snapshot": ch.after_snapshot,
                "cost_domain": "labor_contract",
                "parent_ref": ch.labor_contract_id,
            }
        )
    # normalize contract original_amount: the "变更前" amount for a contract
    # change is the contract's amount before this change (current - delta).
    for row in out:
        if row["domain"] == "contract":
            row["original_amount"] = q2(row["effective_amount"] - row["change_amount"])
    return out


def _change_impacts_enriched(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, *, include_detail: bool = False
) -> list[dict[str, Any]]:
    from app.modules.contracts.models import Contract, PaymentPlan
    from app.modules.cost.models import (
        CostCategory,
        CostCommitment,
        CostCommitmentHistory,
        CostEntry,
    )

    sources = _change_sources(session, tenant_id, project_id)
    parent_ids = list({s["parent_ref"] for s in sources if s.get("parent_ref")})
    commitments_by_parent: dict[uuid.UUID, list[tuple[CostCommitment, str, str]]] = {}
    if parent_ids:
        cm_rows = session.execute(
            select(CostCommitment, CostCategory.code, CostCategory.name)
            .join(CostCategory, CostCategory.id == CostCommitment.cost_category_id)
            .where(
                CostCommitment.tenant_id == tenant_id,
                CostCommitment.project_id == project_id,
                CostCommitment.source_id.in_(parent_ids),
            )
        ).all()
        for cm, ccode, cname in cm_rows:
            commitments_by_parent.setdefault(cm.source_id, []).append((cm, ccode, cname))
    project_budget = _batch_budget(session, tenant_id, [project_id]).get(project_id, ZERO)
    contract_ids = [s["change_id"] for s in sources if s["domain"] == "contract"]
    plan_total_by_contract: dict[uuid.UUID, Decimal] = {}
    if contract_ids:
        parent_contract_ids = list({s["parent_id"] for s in sources if s["domain"] == "contract"})
        for cid, amount in session.execute(
            select(PaymentPlan.contract_id, func.coalesce(func.sum(PaymentPlan.planned_amount), 0))
            .where(
                PaymentPlan.tenant_id == tenant_id,
                PaymentPlan.contract_id.in_(parent_contract_ids),
                PaymentPlan.status != "cancelled",
            )
            .group_by(PaymentPlan.contract_id)
        ).all():
            plan_total_by_contract[cid] = _q(amount)
    entries_by_source: dict[uuid.UUID, list[CostEntry]] = {}
    if include_detail and parent_ids:
        for e in session.execute(
            select(CostEntry).where(
                CostEntry.tenant_id == tenant_id,
                CostEntry.project_id == project_id,
                CostEntry.source_id.in_(parent_ids),
            )
        ).scalars():
            entries_by_source.setdefault(e.source_id, []).append(e)
    history_by_commitment: dict[uuid.UUID, list[CostCommitmentHistory]] = {}
    if include_detail:
        cm_ids = [c[0].id for items in commitments_by_parent.values() for c in items]
        if cm_ids:
            for h in session.execute(
                select(CostCommitmentHistory)
                .where(
                    CostCommitmentHistory.tenant_id == tenant_id,
                    CostCommitmentHistory.commitment_id.in_(cm_ids),
                )
                .order_by(CostCommitmentHistory.created_at.asc())
            ).scalars():
                history_by_commitment.setdefault(h.commitment_id, []).append(h)

    out: list[dict[str, Any]] = []
    for s in sources:
        domain = s["domain"]
        cost_impact: dict[str, Any] | None = None
        budget_impact: dict[str, Any] | None = None
        payment_plan_impact: dict[str, Any]
        if domain == "contract":
            cost_impact = None
            payment_plan_impact = {
                "applicable": True,
                "planned_total": str(plan_total_by_contract.get(s["parent_id"], ZERO)),
                "effective_amount": str(s["effective_amount"]),
                "planned_exceeds_amount": plan_total_by_contract.get(s["parent_id"], ZERO)
                > s["effective_amount"],
                "note": "合同收款计划（收入侧）与合同有效金额对比；非应付付款计划",
            }
            budget_impact = None
        else:
            parent_id = s["parent_ref"]
            cms = commitments_by_parent.get(parent_id, [])
            total_commitment = q2(sum((c[0].commitment_amount for c in cms), ZERO))
            fulfilled = q2(sum((c[0].fulfilled_amount for c in cms), ZERO))
            budget_impact = {
                "budget_amount": str(project_budget),
                "commitment_after": str(total_commitment),
                "variance": str(q2(project_budget - total_commitment)),
                "read_only": True,
                "note": "预算影响仅只读比较（项目有效预算 vs 当前承诺），不修改预算",
            }
            payment_plan_impact = {
                "applicable": False,
                "reason": "no_payable_payment_plan_source",
            }
            if s["status"] == "approved":
                delta = s["change_amount"]
                before = q2(total_commitment - delta)
                cost_impact = {
                    "basis_domain": s["cost_domain"],
                    "commitment_before": str(before),
                    "commitment_after": str(total_commitment),
                    "fulfilled_amount": str(fulfilled),
                    "differential": str(delta),
                    "note": (
                        "无快照前值的推测按 当前承诺-变更额 估算；"
                        "commitment 记录来自 cost_commitments"
                    ),
                }
            else:
                cost_impact = {
                    "basis_domain": s["cost_domain"],
                    "commitment_before": str(total_commitment),
                    "commitment_after": str(total_commitment),
                    "fulfilled_amount": str(fulfilled),
                    "differential": str(ZERO),
                    "note": "仅 approved 变更影响承诺成本",
                }
        item: dict[str, Any] = {
            "domain": domain,
            "change_id": s["change_id"],
            "change_no": s["change_no"],
            "parent_id": s["parent_id"],
            "parent_no": s["parent_no"],
            "parent_name": s.get("parent_name"),
            "original_amount": s["original_amount"],
            "change_amount": s["change_amount"],
            "effective_amount": s["effective_amount"],
            "reason": s["reason"],
            "status": s["status"],
            "submitted_by": s["submitted_by"],
            "submitted_at": s["submitted_at"],
            "reviewed_by": s["reviewed_by"],
            "reviewed_at": s["reviewed_at"],
            "effective_at": s["effective_at"],
            "effective_at_source": s["effective_at_source"],
            "cost_impact": cost_impact,
            "budget_impact": budget_impact,
            "payment_plan_impact": payment_plan_impact,
            "sources": [
                {"type": domain, "id": str(s["parent_id"]), "no": s["parent_no"]},
            ],
        }
        if include_detail:
            item["before_snapshot"] = s["before_snapshot"]
            item["after_snapshot"] = s["after_snapshot"]
            parent_id = s.get("parent_ref")
            cms = commitments_by_parent.get(parent_id, []) if parent_id else []
            item["commitment_history"] = [
                {
                    "commitment_id": str(h.commitment_id),
                    "action": h.action,
                    "snapshot": h.snapshot,
                    "actor_user_id": h.actor_user_id,
                    "created_at": h.created_at,
                }
                for c in cms
                for h in history_by_commitment.get(c[0].id, [])
            ]
            item["cost_entries"] = (
                [
                    {
                        "id": str(e.id),
                        "entry_no": e.entry_no,
                        "entry_type": e.entry_type,
                        "source_domain": e.source_domain,
                        "amount": str(e.amount),
                        "occurred_at": e.occurred_at,
                    }
                    for e in entries_by_source.get(parent_id, [])
                ]
                if parent_id
                else []
            )
            if domain == "contract":
                contract = session.execute(
                    select(Contract).where(
                        Contract.id == s["parent_id"], Contract.tenant_id == tenant_id
                    )
                ).scalar_one_or_none()
                if contract is not None:
                    item["contract"] = {
                        "id": str(contract.id),
                        "contract_no": contract.contract_no,
                        "contract_name": contract.contract_name,
                        "original_amount": str(contract.original_amount),
                        "current_amount": str(contract.current_amount),
                    }
                    plans = (
                        session.execute(
                            select(PaymentPlan)
                            .where(
                                PaymentPlan.contract_id == contract.id,
                                PaymentPlan.tenant_id == tenant_id,
                            )
                            .order_by(PaymentPlan.planned_date.asc())
                        )
                        .scalars()
                        .all()
                    )
                    item["payment_plans"] = [
                        {
                            "id": str(pl.id),
                            "planned_date": pl.planned_date,
                            "planned_amount": str(pl.planned_amount),
                            "status": pl.status,
                        }
                        for pl in plans
                    ]
        out.append(item)
    out.sort(
        key=lambda x: (
            x["effective_at"]
            or x["reviewed_at"]
            or x["submitted_at"]
            or datetime.min.replace(tzinfo=UTC),
            str(x["change_id"]),
        ),
        reverse=True,
    )
    return out


def get_project_change_impacts(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    domain: str | None = None,
    status_filter: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    if domain is not None and domain not in CHANGE_DOMAINS:
        raise ValidationError(
            "domain must be contract|purchase_order|subcontract|labor_contract",
            code="invalid_domain",
        )
    items = _change_impacts_enriched(session, tenant_id, project_id)
    if domain is not None:
        items = [i for i in items if i["domain"] == domain]
    if status_filter is not None:
        items = [i for i in items if i["status"] == status_filter]
    if date_from or date_to:
        start, end = _date_bounds(date_from, date_to)

        def in_range(i: dict[str, Any]) -> bool:
            value = i["effective_at"] or i["reviewed_at"]
            if value is None:
                return False
            if start and value < start:
                return False
            if end and value > end:
                return False
            return True

        items = [i for i in items if in_range(i)]
    summary: dict[str, dict[str, Any]] = {
        d: {
            "count": 0,
            "approved_count": 0,
            "change_amount_total": ZERO,
            "approved_change_amount_total": ZERO,
        }
        for d in CHANGE_DOMAINS
    }
    for i in items:
        s = summary[i["domain"]]
        s["count"] += 1
        s["change_amount_total"] = q2(s["change_amount_total"] + i["change_amount"])
        if i["status"] == "approved":
            s["approved_count"] += 1
            s["approved_change_amount_total"] = q2(
                s["approved_change_amount_total"] + i["change_amount"]
            )
    total = len(items)
    start_idx = (page - 1) * page_size
    page_items = [_jsonify(i) for i in items[start_idx : start_idx + page_size]]
    return {
        "project_id": str(project_id),
        "items": page_items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "summary": _jsonify(summary),
        "domains": list(CHANGE_DOMAINS),
    }


def get_project_change_impact_detail(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, domain: str, change_id: uuid.UUID
) -> dict[str, Any]:
    if domain not in CHANGE_DOMAINS:
        raise ValidationError(
            "domain must be contract|purchase_order|subcontract|labor_contract",
            code="invalid_domain",
        )
    items = _change_impacts_enriched(session, tenant_id, project_id, include_detail=True)
    for item in items:
        if item["domain"] == domain and item["change_id"] == change_id:
            result: dict[str, Any] = _jsonify(item)
            return result
    raise NotFoundError("Change not found")


# ---------------------------------------------------------------------------
# WBS cost metrics (minimal v0.11.0, ADR-009)
# ---------------------------------------------------------------------------


def get_project_wbs_costs(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    include_archived: bool = True,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    from app.modules.cost.models import CostEntry, ProjectCostRecord
    from app.modules.quantity.models import QuantityItem
    from app.modules.wbs.models import WBSNode

    data = quadrants.four_quadrants(
        session, tenant_id, project_id, date_from=date_from, date_to=date_to, group_by="wbs"
    )
    nodes = list(
        session.execute(
            select(WBSNode)
            .where(WBSNode.tenant_id == tenant_id, WBSNode.project_id == project_id)
            .order_by(WBSNode.sort_order, WBSNode.code)
        )
        .scalars()
        .all()
    )
    by_id = {n.id: n for n in nodes}
    direct_budget: dict[uuid.UUID | None, Decimal] = {}
    direct_commit: dict[uuid.UUID | None, Decimal] = {}
    direct_actual: dict[uuid.UUID | None, Decimal] = {}
    for row in data["by_wbs"]:
        key = uuid.UUID(row["wbs_node_id"]) if row["wbs_node_id"] else None
        direct_budget[key] = _q(row["budget_amount"])
        direct_commit[key] = _q(row["commitment_amount"])
        direct_actual[key] = _q(row["actual_amount"])
    # quantities per WBS (cumulative)
    qty_row: dict[uuid.UUID | None, dict[str, Decimal]] = {}
    for wbs_id, planned, approved, completed in session.execute(
        select(
            QuantityItem.wbs_node_id,
            func.coalesce(func.sum(QuantityItem.planned_quantity), 0),
            func.coalesce(func.sum(QuantityItem.approved_quantity), 0),
            func.coalesce(func.sum(QuantityItem.completed_quantity), 0),
        )
        .where(QuantityItem.tenant_id == tenant_id, QuantityItem.project_id == project_id)
        .group_by(QuantityItem.wbs_node_id)
    ).all():
        qty_row[wbs_id] = {
            "planned": q4(Decimal(planned)),
            "approved": q4(Decimal(approved)),
            "completed": q4(Decimal(completed)),
        }
    children: dict[uuid.UUID | None, list[uuid.UUID]] = {}
    for n in nodes:
        children.setdefault(n.parent_id, []).append(n.id)

    def subtree_ids(node_id: uuid.UUID) -> list[uuid.UUID]:
        result = [node_id]
        stack = [node_id]
        while stack:
            cur = stack.pop()
            for ch in children.get(cur, []):
                result.append(ch)
                stack.append(ch)
        return result

    rows: list[dict[str, Any]] = []
    included_nodes = [n for n in nodes if include_archived or n.status == "active"]
    included_set = {n.id for n in included_nodes}
    for n in included_nodes:
        ids = [i for i in subtree_ids(n.id) if i in included_set]
        if n.id not in ids:
            ids.append(n.id)
        budget = q2(sum((direct_budget.get(i, ZERO) for i in ids), ZERO))
        commitment = q2(sum((direct_commit.get(i, ZERO) for i in ids), ZERO))
        actual = q2(sum((direct_actual.get(i, ZERO) for i in ids), ZERO))
        planned = q4(sum((qty_row.get(i, {}).get("planned", ZERO) for i in ids), ZERO))
        approved = q4(sum((qty_row.get(i, {}).get("approved", ZERO) for i in ids), ZERO))
        completed = q4(sum((qty_row.get(i, {}).get("completed", ZERO) for i in ids), ZERO))
        completion_rate = str(q4(completed / approved)) if approved > 0 else None
        rows.append(
            {
                "wbs_node_id": str(n.id),
                "parent_id": str(n.parent_id) if n.parent_id else None,
                "code": n.code,
                "name": n.name,
                "node_type": n.node_type,
                "status": n.status,
                "is_leaf": not children.get(n.id),
                "level": _wbs_level(n, by_id),
                "budget_amount": str(budget),
                "commitment_amount": str(commitment),
                "actual_amount": str(actual),
                "budget_remaining": str(q2(budget - actual)),
                "actual_variance": str(q2(budget - actual)),
                "commitment_variance": str(q2(budget - commitment)),
                "cost_consumption_rate": _ratio(actual, budget),
                "commitment_consumption_rate": _ratio(commitment, budget),
                "actual_over_budget": budget > ZERO and actual > budget,
                "commitment_over_budget": budget > ZERO and commitment > budget,
                "planned_quantity": str(planned),
                "approved_quantity": str(approved),
                "completed_quantity": str(completed),
                "quantity_completion_rate": completion_rate,
                "planned_progress": None,
                "progress_variance": None,
                "progress_note": "计划进度数据来源未裁定（ADR-004），不返回虚构进度",
            }
        )
    unallocated_budget = direct_budget.get(None, ZERO)
    unallocated_commit = direct_commit.get(None, ZERO)
    unallocated_actual = direct_actual.get(None, ZERO)
    legacy_total = ZERO
    legacy_conditions: list[Any] = [
        ProjectCostRecord.tenant_id == tenant_id,
        ProjectCostRecord.project_id == project_id,
        ProjectCostRecord.status == "confirmed",
    ]
    if date_from:
        legacy_conditions.append(ProjectCostRecord.occurred_at >= date_from)
    if date_to:
        legacy_conditions.append(ProjectCostRecord.occurred_at <= date_to)
    legacy_total = _q(
        session.execute(
            select(func.coalesce(func.sum(ProjectCostRecord.amount), 0)).where(*legacy_conditions)
        ).scalar_one()
    )
    unallocated = [
        {
            "wbs_node_id": None,
            "parent_id": None,
            "code": "UNALLOCATED",
            "name": "未分配",
            "node_type": "unallocated",
            "status": "active",
            "is_leaf": True,
            "level": 0,
            "budget_amount": str(unallocated_budget),
            "commitment_amount": str(unallocated_commit),
            "actual_amount": str(unallocated_actual),
            "budget_remaining": str(q2(unallocated_budget - unallocated_actual)),
            "actual_variance": str(q2(unallocated_budget - unallocated_actual)),
            "commitment_variance": str(q2(unallocated_budget - unallocated_commit)),
            "cost_consumption_rate": _ratio(unallocated_actual, unallocated_budget),
            "commitment_consumption_rate": _ratio(unallocated_commit, unallocated_budget),
            "actual_over_budget": unallocated_budget > ZERO
            and unallocated_actual > unallocated_budget,
            "commitment_over_budget": unallocated_budget > ZERO
            and unallocated_commit > unallocated_budget,
            "planned_quantity": "0.0000",
            "approved_quantity": "0.0000",
            "completed_quantity": "0.0000",
            "quantity_completion_rate": None,
            "planned_progress": None,
            "progress_variance": None,
            "progress_note": "无可靠进度数据",
            "is_unallocated": True,
        }
    ]
    legacy_row = {
        "wbs_node_id": None,
        "parent_id": None,
        "code": "LEGACY_MANUAL",
        "name": "未分配（历史手工成本）",
        "node_type": "legacy_manual",
        "status": "active",
        "is_leaf": True,
        "level": 0,
        "budget_amount": "0.00",
        "commitment_amount": "0.00",
        "actual_amount": str(legacy_total),
        "budget_remaining": str(q2(-legacy_total)),
        "actual_variance": str(q2(-legacy_total)),
        "commitment_variance": "0.00",
        "cost_consumption_rate": None,
        "commitment_consumption_rate": None,
        "actual_over_budget": False,
        "commitment_over_budget": False,
        "planned_quantity": "0.0000",
        "approved_quantity": "0.0000",
        "completed_quantity": "0.0000",
        "quantity_completion_rate": None,
        "planned_progress": None,
        "progress_variance": None,
        "progress_note": "历史手工成本无 WBS 字段，不强行分配",
        "is_unallocated": True,
        "_legacy": True,
    }
    _ = CostEntry
    return {
        "project_id": str(project_id),
        "date_from": date_from,
        "date_to": date_to,
        "include_archived": include_archived,
        "nodes": rows,
        "unallocated": unallocated,
        "legacy_manual": (
            [{k: v for k, v in legacy_row.items() if k != "_legacy"}] if legacy_total > ZERO else []
        ),
        "basis": (
            "four_quadrants(group_by=wbs) recursive in-memory tree aggregation; "
            "no N+1 per node query"
        ),
        "progress_note": (
            "计划进度/进度偏差无可靠数据来源（ADR-004），返回 null；不使用成本消耗率替代工程进度"
        ),
    }


def _wbs_level(node: Any, by_id: dict[uuid.UUID, Any]) -> int:
    level = 1
    cur = node
    seen: set[uuid.UUID] = set()
    while cur.parent_id is not None and cur.parent_id in by_id and cur.parent_id not in seen:
        seen.add(cur.parent_id)
        cur = by_id[cur.parent_id]
        level += 1
    return level


def get_project_wbs_cost_detail(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    wbs_id: uuid.UUID,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    from app.modules.budget.models import ProjectBudget, ProjectBudgetItem
    from app.modules.cost.models import CostCommitment, CostEntry
    from app.modules.quantity.models import QuantityItem
    from app.modules.wbs.models import WBSNode

    node = session.execute(
        select(WBSNode).where(
            WBSNode.id == wbs_id, WBSNode.tenant_id == tenant_id, WBSNode.project_id == project_id
        )
    ).scalar_one_or_none()
    if node is None:
        raise NotFoundError("WBS node not found")
    data = get_project_wbs_costs(
        session, tenant_id, project_id, include_archived=True, date_from=date_from, date_to=date_to
    )
    row = next((r for r in data["nodes"] if r["wbs_node_id"] == str(wbs_id)), None)
    quantities = (
        session.execute(
            select(QuantityItem)
            .where(
                QuantityItem.tenant_id == tenant_id,
                QuantityItem.project_id == project_id,
                QuantityItem.wbs_node_id == wbs_id,
            )
            .order_by(QuantityItem.code)
        )
        .scalars()
        .all()
    )
    entries_stmt = select(CostEntry).where(
        CostEntry.tenant_id == tenant_id,
        CostEntry.project_id == project_id,
        CostEntry.wbs_node_id == wbs_id,
    )
    if date_from:
        entries_stmt = entries_stmt.where(CostEntry.occurred_at >= date_from)
    if date_to:
        entries_stmt = entries_stmt.where(CostEntry.occurred_at <= date_to)
    entries = (
        session.execute(
            entries_stmt.order_by(CostEntry.occurred_at.desc(), CostEntry.created_at.desc()).limit(
                500
            )
        )
        .scalars()
        .all()
    )
    cats = quadrants._cat_map(session, tenant_id)
    commitments = (
        session.execute(
            select(CostCommitment)
            .where(
                CostCommitment.tenant_id == tenant_id,
                CostCommitment.project_id == project_id,
                CostCommitment.wbs_node_id == wbs_id,
            )
            .order_by(CostCommitment.created_at.desc())
        )
        .scalars()
        .all()
    )
    budget = session.execute(
        select(ProjectBudget).where(
            ProjectBudget.tenant_id == tenant_id, ProjectBudget.project_id == project_id
        )
    ).scalar_one_or_none()
    budget_items: list[dict[str, Any]] = []
    if budget is not None and budget.effective_version_id is not None:
        for bi in session.execute(
            select(ProjectBudgetItem).where(
                ProjectBudgetItem.version_id == budget.effective_version_id,
                ProjectBudgetItem.wbs_node_id == wbs_id,
            )
        ).scalars():
            ccode, cname = cats.get(bi.cost_category_id, ("", ""))
            budget_items.append(
                {
                    "id": str(bi.id),
                    "cost_category_id": str(bi.cost_category_id),
                    "cost_category_code": ccode,
                    "cost_category_name": cname,
                    "name": bi.name,
                    "quantity": str(bi.quantity),
                    "unit_price": str(bi.unit_price),
                    "amount": str(bi.amount),
                }
            )
    children = data["nodes"]
    result: dict[str, Any] = _jsonify(
        {
            "project_id": str(project_id),
            "wbs_node_id": str(wbs_id),
            "node": {
                "id": str(node.id),
                "parent_id": str(node.parent_id) if node.parent_id else None,
                "code": node.code,
                "name": node.name,
                "node_type": node.node_type,
                "status": node.status,
            },
            "summary": row,
            "quantities": [
                {
                    "id": str(q.id),
                    "code": q.code,
                    "name": q.name,
                    "unit": q.unit,
                    "planned_quantity": str(q.planned_quantity),
                    "approved_quantity": str(q.approved_quantity),
                    "completed_quantity": str(q.completed_quantity),
                }
                for q in quantities
            ],
            "budget_items": budget_items,
            "commitments": [
                {
                    "id": str(c.id),
                    "source_domain": c.source_domain,
                    "source_id": str(c.source_id),
                    "source_line_id": str(c.source_line_id),
                    "commitment_amount": str(c.commitment_amount),
                    "fulfilled_amount": str(c.fulfilled_amount),
                    "status": c.status,
                }
                for c in commitments
            ],
            "cost_entries": [
                {
                    "id": str(e.id),
                    "entry_no": e.entry_no,
                    "entry_type": e.entry_type,
                    "source_domain": e.source_domain,
                    "source_id": str(e.source_id),
                    "source_line_id": str(e.source_line_id),
                    "cost_category_id": str(e.cost_category_id),
                    "cost_category_name": cats.get(e.cost_category_id, ("", ""))[1],
                    "amount": str(e.amount),
                    "occurred_at": e.occurred_at,
                    "description": e.description,
                }
                for e in entries
            ],
            "children": [r for r in children if r.get("parent_id") == str(wbs_id)],
            "date_from": date_from,
            "date_to": date_to,
        }
    )
    return result


# ---------------------------------------------------------------------------
# Helpers shared with alerts
# ---------------------------------------------------------------------------


def fraud_fingerprint(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
