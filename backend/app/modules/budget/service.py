"""Project budget version services (target cost)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.pagination import PageParams
from app.core.tenant_dependencies import Principal
from app.modules.budget.models import (
    ProjectBudget,
    ProjectBudgetAdjustment,
    ProjectBudgetAdjustmentItem,
    ProjectBudgetApproval,
    ProjectBudgetItem,
    ProjectBudgetVersion,
)
from app.modules.budget.schemas import (
    AdjustmentCreate,
    AdjustmentOut,
    ApprovalOut,
    BudgetItemOut,
    BudgetSummaryOut,
    BudgetVersionCreate,
    BudgetVersionOut,
    BudgetVersionSummary,
    BudgetVersionUpdate,
    ReviewRequest,
    VersionCompareLine,
    VersionCompareOut,
)
from app.modules.v010_common import (
    ZERO,
    audit,
    ensure_category,
    forbid_self_review,
    q2,
    q4,
)


def _line_amount(quantity: Decimal, unit_price: Decimal) -> Decimal:
    return q2(q4(quantity) * q4(unit_price))


def _version_out(session: Session, version: ProjectBudgetVersion) -> BudgetVersionOut:
    items = (
        session.execute(
            select(ProjectBudgetItem)
            .where(ProjectBudgetItem.version_id == version.id)
            .order_by(ProjectBudgetItem.line_no.asc())
        )
        .scalars()
        .all()
    )
    out = BudgetVersionOut.model_validate(version)
    out.items = [BudgetItemOut.model_validate(i) for i in items]
    return out


def ensure_budget(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> ProjectBudget:
    budget = session.execute(
        select(ProjectBudget).where(
            ProjectBudget.tenant_id == tenant_id, ProjectBudget.project_id == project_id
        )
    ).scalar_one_or_none()
    if budget is None:
        budget = ProjectBudget(tenant_id=tenant_id, project_id=project_id, status="active")
        session.add(budget)
        session.flush()
    return budget


def _get_budget(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> ProjectBudget:
    budget = session.execute(
        select(ProjectBudget).where(
            ProjectBudget.tenant_id == tenant_id, ProjectBudget.project_id == project_id
        )
    ).scalar_one_or_none()
    if budget is None:
        raise NotFoundError("Budget not found")
    return budget


def get_summary(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> BudgetSummaryOut:
    budget = session.execute(
        select(ProjectBudget).where(
            ProjectBudget.tenant_id == tenant_id, ProjectBudget.project_id == project_id
        )
    ).scalar_one_or_none()
    if budget is None:
        raise NotFoundError("Budget not found")
    versions = (
        session.execute(
            select(ProjectBudgetVersion)
            .where(ProjectBudgetVersion.budget_id == budget.id)
            .order_by(ProjectBudgetVersion.version_no.desc())
        )
        .scalars()
        .all()
    )
    effective = next((v for v in versions if v.status == "approved"), None)
    return BudgetSummaryOut(
        budget_id=budget.id,
        project_id=budget.project_id,
        currency=budget.currency,
        effective_version_id=budget.effective_version_id,
        effective_total_amount=effective.total_amount if effective else ZERO,
        versions=[BudgetVersionSummary.model_validate(v) for v in versions],
    )


def list_versions(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams
) -> tuple[list[BudgetVersionSummary], int]:
    budget = _get_budget(session, tenant_id, project_id)
    rows = (
        session.execute(
            select(ProjectBudgetVersion)
            .where(ProjectBudgetVersion.budget_id == budget.id)
            .order_by(ProjectBudgetVersion.version_no.desc())
            .offset(params.offset)
            .limit(params.limit)
        )
        .scalars()
        .all()
    )
    total = len(
        session.execute(
            select(ProjectBudgetVersion.id).where(ProjectBudgetVersion.budget_id == budget.id)
        ).all()
    )
    return [BudgetVersionSummary.model_validate(v) for v in rows], total


def get_version(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, version_id: uuid.UUID
) -> BudgetVersionOut:
    version = session.execute(
        select(ProjectBudgetVersion).where(
            ProjectBudgetVersion.id == version_id,
            ProjectBudgetVersion.tenant_id == tenant_id,
            ProjectBudgetVersion.project_id == project_id,
        )
    ).scalar_one_or_none()
    if version is None:
        raise NotFoundError("Budget version not found")
    return _version_out(session, version)


def create_version(
    session: Session,
    principal: Principal,
    project_id: uuid.UUID,
    payload: BudgetVersionCreate,
) -> BudgetVersionOut:
    budget = ensure_budget(session, principal.tenant_id, project_id)
    if payload.change_type != "initial":
        raise ValidationError("Use adjustments endpoint for adjustments", code="invalid_change_type")
    existing_initial = session.execute(
        select(ProjectBudgetVersion.id).where(
            ProjectBudgetVersion.budget_id == budget.id,
            ProjectBudgetVersion.change_type == "initial",
            ProjectBudgetVersion.status.in_(("draft", "submitted", "approved")),
        )
    ).scalar_one_or_none()
    if existing_initial is not None:
        raise ConflictError("Initial budget version already exists", code="initial_version_exists")
    next_no = (
        session.execute(
            select(ProjectBudgetVersion.version_no)
            .where(ProjectBudgetVersion.budget_id == budget.id)
            .order_by(ProjectBudgetVersion.version_no.desc())
            .limit(1)
        ).scalar_one_or_none()
        or 0
    ) + 1
    total = ZERO
    items: list[ProjectBudgetItem] = []
    for idx, item in enumerate(payload.items, start=1):
        ensure_category(session, principal.tenant_id, item.cost_category_id)
        if item.quantity < 0 or item.unit_price < 0:
            raise ValidationError("Budget quantity/price must be non-negative", code="invalid_amount")
        amount = _line_amount(item.quantity, item.unit_price)
        total += amount
        items.append(
            ProjectBudgetItem(
                tenant_id=principal.tenant_id,
                project_id=project_id,
                line_no=idx,
                cost_category_id=item.cost_category_id,
                wbs_node_id=item.wbs_node_id,
                name=item.name,
                unit=item.unit,
                quantity=q4(item.quantity),
                unit_price=q4(item.unit_price),
                amount=amount,
                tax_included=payload.tax_included,
                remark=item.remark,
            )
        )
    version = ProjectBudgetVersion(
        tenant_id=principal.tenant_id,
        project_id=project_id,
        budget_id=budget.id,
        version_no=next_no,
        status="draft",
        change_type="initial",
        reason=payload.reason,
        tax_included=payload.tax_included,
        total_amount=q2(total),
        created_by=principal.user_id,
    )
    session.add(version)
    session.flush()
    for budget_item in items:
        budget_item.version_id = version.id
        session.add(budget_item)
    session.flush()
    audit(session, principal, "budget.created", "budget_version", version.id, {"version_no": next_no, "total_amount": str(version.total_amount)})
    out = _version_out(session, version)
    session.commit()
    return out


def update_version(
    session: Session,
    principal: Principal,
    project_id: uuid.UUID,
    version_id: uuid.UUID,
    payload: BudgetVersionUpdate,
) -> BudgetVersionOut:
    version = session.execute(
        select(ProjectBudgetVersion)
        .where(
            ProjectBudgetVersion.id == version_id,
            ProjectBudgetVersion.tenant_id == principal.tenant_id,
            ProjectBudgetVersion.project_id == project_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if version is None:
        raise NotFoundError("Budget version not found")
    if version.status != "draft":
        raise ConflictError("Only draft budget versions can be edited", code="invalid_status")
    changes = payload.model_dump(exclude_unset=True)
    if "tax_included" in changes and payload.tax_included is not None:
        version.tax_included = payload.tax_included
        for item in session.execute(select(ProjectBudgetItem).where(ProjectBudgetItem.version_id == version.id)).scalars():
            item.tax_included = payload.tax_included
    if payload.items is not None:
        for old in session.execute(select(ProjectBudgetItem).where(ProjectBudgetItem.version_id == version.id)).scalars():
            session.delete(old)
        session.flush()
        total = ZERO
        for idx, input_item in enumerate(payload.items, start=1):
            ensure_category(session, principal.tenant_id, input_item.cost_category_id)
            amount = _line_amount(input_item.quantity, input_item.unit_price)
            total += amount
            session.add(
                ProjectBudgetItem(
                    tenant_id=principal.tenant_id,
                    project_id=project_id,
                    version_id=version.id,
                    line_no=idx,
                    cost_category_id=input_item.cost_category_id,
                    wbs_node_id=input_item.wbs_node_id,
                    name=input_item.name,
                    unit=input_item.unit,
                    quantity=q4(input_item.quantity),
                    unit_price=q4(input_item.unit_price),
                    amount=amount,
                    tax_included=version.tax_included,
                    remark=input_item.remark,
                )
            )
        version.total_amount = q2(total)
    session.flush()
    audit(session, principal, "budget.updated", "budget_version", version.id, {"fields": sorted(changes.keys())})
    out = _version_out(session, version)
    session.commit()
    return out


def submit_version(
    session: Session, principal: Principal, project_id: uuid.UUID, version_id: uuid.UUID
) -> BudgetVersionOut:
    version = session.execute(
        select(ProjectBudgetVersion)
        .where(
            ProjectBudgetVersion.id == version_id,
            ProjectBudgetVersion.tenant_id == principal.tenant_id,
            ProjectBudgetVersion.project_id == project_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if version is None:
        raise NotFoundError("Budget version not found")
    if version.status != "draft":
        raise ConflictError("Only draft budget versions can be submitted", code="invalid_status")
    pending = session.execute(
        select(ProjectBudgetVersion.id).where(
            ProjectBudgetVersion.budget_id == version.budget_id,
            ProjectBudgetVersion.id != version.id,
            ProjectBudgetVersion.status == "submitted",
        )
    ).scalar_one_or_none()
    if pending is not None:
        raise ConflictError("Another budget version is already submitted", code="pending_version_exists")
    version.status = "submitted"
    version.submitted_by = principal.user_id
    version.submitted_at = __import__("datetime").datetime.now(__import__("datetime").UTC)
    audit(session, principal, "budget.submitted", "budget_version", version.id, {"version_no": version.version_no, "total_amount": str(version.total_amount)})
    out = _version_out(session, version)
    session.commit()
    return out


def review_version(
    session: Session,
    principal: Principal,
    project_id: uuid.UUID,
    version_id: uuid.UUID,
    payload: ReviewRequest,
) -> BudgetVersionOut:
    version = session.execute(
        select(ProjectBudgetVersion)
        .where(
            ProjectBudgetVersion.id == version_id,
            ProjectBudgetVersion.tenant_id == principal.tenant_id,
            ProjectBudgetVersion.project_id == project_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if version is None:
        raise NotFoundError("Budget version not found")
    if version.status != "submitted":
        raise ConflictError("Only submitted budget versions can be reviewed", code="invalid_status")
    forbid_self_review(version.submitted_by, principal.user_id)
    budget = session.execute(
        select(ProjectBudget).where(ProjectBudget.id == version.budget_id).with_for_update()
    ).scalar_one()
    now = __import__("datetime").datetime.now(__import__("datetime").UTC)
    version.reviewed_by = principal.user_id
    version.reviewed_at = now
    version.review_comment = payload.comment
    if payload.approve:
        current = session.execute(
            select(ProjectBudgetVersion)
            .where(
                ProjectBudgetVersion.budget_id == budget.id,
                ProjectBudgetVersion.status == "approved",
                ProjectBudgetVersion.id != version.id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if current is not None:
            current.status = "superseded"
            session.flush()
        version.status = "approved"
        budget.effective_version_id = version.id
    else:
        version.status = "rejected"
    session.add(
        ProjectBudgetApproval(
            tenant_id=principal.tenant_id,
            project_id=project_id,
            version_id=version.id,
            actor_user_id=principal.user_id,
            actor_membership_id=principal.membership_id,
            decision="approved" if payload.approve else "rejected",
            comment=payload.comment,
        )
    )
    audit(
        session,
        principal,
        "budget.approved" if payload.approve else "budget.rejected",
        "budget_version",
        version.id,
        {"version_no": version.version_no, "total_amount": str(version.total_amount), "decision": version.status},
        reason=payload.comment,
    )
    out = _version_out(session, version)
    session.commit()
    return out


def cancel_version(
    session: Session, principal: Principal, project_id: uuid.UUID, version_id: uuid.UUID
) -> BudgetVersionOut:
    version = session.execute(
        select(ProjectBudgetVersion)
        .where(
            ProjectBudgetVersion.id == version_id,
            ProjectBudgetVersion.tenant_id == principal.tenant_id,
            ProjectBudgetVersion.project_id == project_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if version is None:
        raise NotFoundError("Budget version not found")
    if version.status not in ("draft", "submitted"):
        raise ConflictError("Only draft/submitted versions can be cancelled", code="invalid_status")
    version.status = "cancelled"
    audit(session, principal, "budget.cancelled", "budget_version", version.id, {"version_no": version.version_no})
    out = _version_out(session, version)
    session.commit()
    return out


def create_adjustment(
    session: Session, principal: Principal, project_id: uuid.UUID, payload: AdjustmentCreate
) -> AdjustmentOut:
    budget = _get_budget(session, principal.tenant_id, project_id)
    effective = session.execute(
        select(ProjectBudgetVersion).where(
            ProjectBudgetVersion.budget_id == budget.id,
            ProjectBudgetVersion.status == "approved",
        )
    ).scalar_one_or_none()
    base_id = payload.base_version_id or (effective.id if effective else None)
    if base_id is None:
        raise ConflictError("No effective budget version to adjust", code="no_effective_budget")
    base = session.execute(
        select(ProjectBudgetVersion).where(
            ProjectBudgetVersion.id == base_id, ProjectBudgetVersion.budget_id == budget.id
        )
    ).scalar_one_or_none()
    if base is None:
        raise NotFoundError("Base budget version not found")
    if base.status != "approved":
        raise ConflictError("Adjustments require an effective base version", code="base_not_effective")
    adj = ProjectBudgetAdjustment(
        tenant_id=principal.tenant_id,
        project_id=project_id,
        budget_id=budget.id,
        adjustment_no=f"TZ-{uuid.uuid4().hex[:10].upper()}",
        base_version_id=base.id,
        reason=payload.reason,
        status="draft",
        created_by=principal.user_id,
    )
    session.add(adj)
    session.flush()
    for item in payload.items:
        ensure_category(session, principal.tenant_id, item.cost_category_id)
        session.add(
            ProjectBudgetAdjustmentItem(
                tenant_id=principal.tenant_id,
                project_id=project_id,
                adjustment_id=adj.id,
                cost_category_id=item.cost_category_id,
                wbs_node_id=item.wbs_node_id,
                name=item.name,
                unit=item.unit,
                quantity_delta=q4(item.quantity_delta),
                unit_price=q4(item.unit_price),
                amount_delta=q2(item.amount_delta),
                remark=item.remark,
            )
        )
    session.flush()
    audit(session, principal, "budget.adjusted", "budget_adjustment", adj.id, {"adjustment_no": adj.adjustment_no, "base_version_id": str(base.id)})
    out = AdjustmentOut.model_validate(adj)
    session.commit()
    return out


def list_adjustments(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams
) -> tuple[list[AdjustmentOut], int]:
    budget = _get_budget(session, tenant_id, project_id)
    rows = (
        session.execute(
            select(ProjectBudgetAdjustment)
            .where(ProjectBudgetAdjustment.budget_id == budget.id)
            .order_by(ProjectBudgetAdjustment.created_at.desc())
            .offset(params.offset)
            .limit(params.limit)
        )
        .scalars()
        .all()
    )
    total = len(
        session.execute(select(ProjectBudgetAdjustment.id).where(ProjectBudgetAdjustment.budget_id == budget.id)).all()
    )
    return [AdjustmentOut.model_validate(r) for r in rows], total


def submit_adjustment(
    session: Session, principal: Principal, project_id: uuid.UUID, adjustment_id: uuid.UUID
) -> AdjustmentOut:
    adj = session.execute(
        select(ProjectBudgetAdjustment)
        .where(
            ProjectBudgetAdjustment.id == adjustment_id,
            ProjectBudgetAdjustment.tenant_id == principal.tenant_id,
            ProjectBudgetAdjustment.project_id == project_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if adj is None:
        raise NotFoundError("Budget adjustment not found")
    if adj.status != "draft":
        raise ConflictError("Only draft adjustments can be submitted", code="invalid_status")
    adj.status = "submitted"
    adj.submitted_by = principal.user_id
    adj.submitted_at = __import__("datetime").datetime.now(__import__("datetime").UTC)
    audit(session, principal, "budget.submitted", "budget_adjustment", adj.id, {"adjustment_no": adj.adjustment_no})
    out = AdjustmentOut.model_validate(adj)
    session.commit()
    return out


def review_adjustment(
    session: Session,
    principal: Principal,
    project_id: uuid.UUID,
    adjustment_id: uuid.UUID,
    payload: ReviewRequest,
) -> AdjustmentOut:
    adj = session.execute(
        select(ProjectBudgetAdjustment)
        .where(
            ProjectBudgetAdjustment.id == adjustment_id,
            ProjectBudgetAdjustment.tenant_id == principal.tenant_id,
            ProjectBudgetAdjustment.project_id == project_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if adj is None:
        raise NotFoundError("Budget adjustment not found")
    if adj.status != "submitted":
        raise ConflictError("Only submitted adjustments can be reviewed", code="invalid_status")
    forbid_self_review(adj.submitted_by, principal.user_id)
    budget = session.execute(
        select(ProjectBudget).where(ProjectBudget.id == adj.budget_id).with_for_update()
    ).scalar_one()
    now = __import__("datetime").datetime.now(__import__("datetime").UTC)
    adj.reviewed_by = principal.user_id
    adj.reviewed_at = now
    adj.review_comment = payload.comment
    if not payload.approve:
        adj.status = "rejected"
        session.add(
            ProjectBudgetApproval(
                tenant_id=principal.tenant_id, project_id=project_id,
                adjustment_id=adj.id, actor_user_id=principal.user_id,
                actor_membership_id=principal.membership_id, decision="rejected", comment=payload.comment,
            )
        )
        audit(session, principal, "budget.rejected", "budget_adjustment", adj.id, reason=payload.comment)
        out = AdjustmentOut.model_validate(adj)
        session.commit()
        return out
    base = session.execute(
        select(ProjectBudgetVersion).where(
            ProjectBudgetVersion.id == adj.base_version_id,
            ProjectBudgetVersion.budget_id == budget.id,
        )
    ).scalar_one_or_none()
    if base is None or base.status != "approved":
        raise ConflictError("Base version is no longer effective", code="base_not_effective")
    base_items = session.execute(
        select(ProjectBudgetItem).where(ProjectBudgetItem.version_id == base.id).order_by(ProjectBudgetItem.line_no)
    ).scalars().all()
    deltas = session.execute(
        select(ProjectBudgetAdjustmentItem).where(ProjectBudgetAdjustmentItem.adjustment_id == adj.id)
    ).scalars().all()
    next_no = (
        session.execute(
            select(ProjectBudgetVersion.version_no)
            .where(ProjectBudgetVersion.budget_id == budget.id)
            .order_by(ProjectBudgetVersion.version_no.desc())
            .limit(1)
        ).scalar_one()
        + 1
    )
    # Build merged items: same (category, wbs) delta merged into new version items.
    merged: dict[tuple[uuid.UUID, uuid.UUID | None], dict[str, Any]] = {}
    for item in base_items:
        key = (item.cost_category_id, item.wbs_node_id)
        merged[key] = {
            "cost_category_id": item.cost_category_id,
            "wbs_node_id": item.wbs_node_id,
            "name": item.name,
            "unit": item.unit,
            "quantity": item.quantity,
            "unit_price": item.unit_price,
            "amount": item.amount,
            "remark": item.remark,
        }
    for d in deltas:
        key = (d.cost_category_id, d.wbs_node_id)
        cur = merged.get(key)
        if cur is None:
            cur = {
                "cost_category_id": d.cost_category_id,
                "wbs_node_id": d.wbs_node_id,
                "name": d.name,
                "unit": d.unit,
                "quantity": ZERO,
                "unit_price": d.unit_price,
                "amount": ZERO,
                "remark": d.remark,
            }
            merged[key] = cur
        cur["quantity"] = q4(cur["quantity"] + d.quantity_delta)
        cur["amount"] = q2(cur["amount"] + d.amount_delta)
        if cur["quantity"] < 0 or cur["amount"] < 0:
            raise ValidationError("Adjustment results in negative budget line", code="negative_budget_line")
    new_version = ProjectBudgetVersion(
        tenant_id=principal.tenant_id,
        project_id=project_id,
        budget_id=budget.id,
        version_no=next_no,
        status="draft",
        change_type="adjustment",
        reason=adj.reason,
        tax_included=base.tax_included,
        total_amount=ZERO,
        created_by=principal.user_id,
    )
    session.add(new_version)
    session.flush()
    total = ZERO
    for idx, cur in enumerate(merged.values(), start=1):
        total += cur["amount"]
        session.add(
            ProjectBudgetItem(
                tenant_id=principal.tenant_id,
                project_id=project_id,
                version_id=new_version.id,
                line_no=idx,
                cost_category_id=cur["cost_category_id"],
                wbs_node_id=cur["wbs_node_id"],
                name=cur["name"],
                unit=cur["unit"],
                quantity=q4(cur["quantity"]),
                unit_price=q4(cur["unit_price"]),
                amount=q2(cur["amount"]),
                tax_included=base.tax_included,
                remark=cur["remark"],
            )
        )
    new_version.total_amount = q2(total)
    new_version.status = "submitted"
    new_version.submitted_by = adj.submitted_by or principal.user_id
    new_version.submitted_at = now
    session.flush()
    # Approve new version and supersede old effective version.
    base.status = "superseded"
    session.flush()
    new_version.status = "approved"
    new_version.reviewed_by = principal.user_id
    new_version.reviewed_at = now
    new_version.review_comment = payload.comment
    budget.effective_version_id = new_version.id
    adj.status = "approved"
    adj.result_version_id = new_version.id
    session.add(
        ProjectBudgetApproval(
            tenant_id=principal.tenant_id, project_id=project_id, version_id=new_version.id,
            adjustment_id=adj.id, actor_user_id=principal.user_id,
            actor_membership_id=principal.membership_id, decision="approved", comment=payload.comment,
        )
    )
    audit(
        session, principal, "budget.approved", "budget_adjustment", adj.id,
        {"adjustment_no": adj.adjustment_no, "result_version_id": str(new_version.id), "total_amount": str(new_version.total_amount)},
        reason=payload.comment,
    )
    out = AdjustmentOut.model_validate(adj)
    session.commit()
    return out


def list_approvals(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, version_id: uuid.UUID
) -> list[ApprovalOut]:
    rows = (
        session.execute(
            select(ProjectBudgetApproval)
            .where(
                ProjectBudgetApproval.tenant_id == tenant_id,
                ProjectBudgetApproval.project_id == project_id,
                ProjectBudgetApproval.version_id == version_id,
            )
            .order_by(ProjectBudgetApproval.created_at.asc())
        )
        .scalars()
        .all()
    )
    return [ApprovalOut.model_validate(r) for r in rows]


def compare_versions(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, from_id: uuid.UUID, to_id: uuid.UUID
) -> VersionCompareOut:
    def _load(vid: uuid.UUID) -> dict[tuple[uuid.UUID, uuid.UUID | None], tuple[str, Decimal]]:
        version = session.execute(
            select(ProjectBudgetVersion).where(
                ProjectBudgetVersion.id == vid,
                ProjectBudgetVersion.tenant_id == tenant_id,
                ProjectBudgetVersion.project_id == project_id,
            )
        ).scalar_one_or_none()
        if version is None:
            raise NotFoundError("Budget version not found")
        items = session.execute(select(ProjectBudgetItem).where(ProjectBudgetItem.version_id == vid)).scalars().all()
        result: dict[tuple[uuid.UUID, uuid.UUID | None], tuple[str, Decimal]] = {}
        for item in items:
            key = (item.cost_category_id, item.wbs_node_id)
            name, amt = result.get(key, (item.name, ZERO))
            result[key] = (name, q2(amt + item.amount))
        return result

    a = _load(from_id)
    b = _load(to_id)
    lines: list[VersionCompareLine] = []
    for key in sorted(set(a) | set(b), key=lambda k: (str(k[0]), str(k[1]))):
        fallback = (b.get(key) or a.get(key))
        name = fallback[0] if fallback else ""
        from_amt = a[key][1] if key in a else ZERO
        to_amt = b[key][1] if key in b else ZERO
        lines.append(
            VersionCompareLine(
                cost_category_id=key[0], wbs_node_id=key[1], name=name,
                from_amount=from_amt, to_amount=to_amt, delta=q2(to_amt - from_amt),
            )
        )
    return VersionCompareOut(from_version_id=from_id, to_version_id=to_id, lines=lines)


def effective_budget_totals(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    cost_category_id: uuid.UUID | None = None,
    wbs_node_id: uuid.UUID | None = None,
) -> tuple[Decimal, dict[uuid.UUID, Decimal], dict[uuid.UUID | None, Decimal]]:
    budget = session.execute(
        select(ProjectBudget).where(
            ProjectBudget.tenant_id == tenant_id, ProjectBudget.project_id == project_id
        )
    ).scalar_one_or_none()
    if budget is None or budget.effective_version_id is None:
        return ZERO, {}, {}
    stmt = select(ProjectBudgetItem).where(ProjectBudgetItem.version_id == budget.effective_version_id)
    if cost_category_id is not None:
        stmt = stmt.where(ProjectBudgetItem.cost_category_id == cost_category_id)
    if wbs_node_id is not None:
        stmt = stmt.where(ProjectBudgetItem.wbs_node_id == wbs_node_id)
    items = session.execute(stmt).scalars().all()
    total = ZERO
    by_cat: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    by_wbs: dict[uuid.UUID | None, Decimal] = defaultdict(lambda: ZERO)
    for item in items:
        total = q2(total + item.amount)
        by_cat[item.cost_category_id] = q2(by_cat[item.cost_category_id] + item.amount)
        by_wbs[item.wbs_node_id] = q2(by_wbs[item.wbs_node_id] + item.amount)
    return total, dict(by_cat), dict(by_wbs)
