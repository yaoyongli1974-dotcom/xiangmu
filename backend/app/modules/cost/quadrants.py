"""Cost four-quadrants summary, reconciliation and ledger detail queries."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.pagination import PageParams
from app.core.tenant_dependencies import Principal
from app.modules.budget.service import effective_budget_totals
from app.modules.cost.models import (
    CostCategory,
    CostCommitment,
    CostEntry,
    CostReconciliationIssue,
    CostReconciliationRun,
    ProjectCostRecord,
)
from app.modules.v010_common import ZERO, audit, q2, q4


def _cat_map(session: Session, tenant_id: uuid.UUID) -> dict[uuid.UUID, tuple[str, str]]:
    rows = session.execute(select(CostCategory.id, CostCategory.code, CostCategory.name).where(CostCategory.tenant_id == tenant_id)).all()
    return {r[0]: (r[1], r[2]) for r in rows}


def _wbs_map(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> dict[uuid.UUID, tuple[str, str]]:
    from app.modules.wbs.models import WBSNode

    rows = session.execute(
        select(WBSNode.id, WBSNode.code, WBSNode.name).where(WBSNode.tenant_id == tenant_id, WBSNode.project_id == project_id)
    ).all()
    return {r[0]: (r[1], r[2]) for r in rows}


def _actual_by_dimension(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, date_from: date | None, date_to: date | None) -> tuple[Decimal, dict[uuid.UUID, Decimal], dict[uuid.UUID | None, Decimal], Decimal]:
    """Returns (business_actual, by_cat, by_wbs, legacy_manual)."""
    entries_stmt = select(CostEntry).where(CostEntry.tenant_id == tenant_id, CostEntry.project_id == project_id)
    if date_from:
        entries_stmt = entries_stmt.where(CostEntry.occurred_at >= date_from)
    if date_to:
        entries_stmt = entries_stmt.where(CostEntry.occurred_at <= date_to)
    entries = session.execute(entries_stmt).scalars().all()
    business = ZERO
    by_cat: dict[uuid.UUID, Decimal] = {}
    by_wbs: dict[uuid.UUID | None, Decimal] = {}
    for e in entries:
        signed = e.amount if e.entry_type == "actual" else -e.amount
        business = q2(business + signed)
        by_cat[e.cost_category_id] = q2(by_cat.get(e.cost_category_id, ZERO) + signed)
        by_wbs[e.wbs_node_id] = q2(by_wbs.get(e.wbs_node_id, ZERO) + signed)
    legacy_stmt = select(ProjectCostRecord).where(
        ProjectCostRecord.tenant_id == tenant_id,
        ProjectCostRecord.project_id == project_id,
        ProjectCostRecord.status == "confirmed",
    )
    if date_from:
        legacy_stmt = legacy_stmt.where(ProjectCostRecord.occurred_at >= date_from)
    if date_to:
        legacy_stmt = legacy_stmt.where(ProjectCostRecord.occurred_at <= date_to)
    legacy_rows = session.execute(legacy_stmt).scalars().all()
    legacy = ZERO
    for r in legacy_rows:
        legacy = q2(legacy + r.amount)
        by_cat[r.cost_category_id] = q2(by_cat.get(r.cost_category_id, ZERO) + r.amount)
    return business, by_cat, by_wbs, legacy


def _commitment_totals(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> tuple[Decimal, Decimal, Decimal, dict[uuid.UUID, Decimal], dict[uuid.UUID | None, Decimal]]:
    # v0.11.0 (F-1): commitments that were fully fulfilled transition to
    # status="closed"; they remain part of the commitment quadrants (total
    # commitment and fulfilled commitment) but contribute zero to the open
    # (unfulfilled) commitment. Cancelled/released commitments are excluded.
    rows = session.execute(
        select(CostCommitment).where(
            CostCommitment.tenant_id == tenant_id,
            CostCommitment.project_id == project_id,
            CostCommitment.status.in_(("active", "closed")),
        )
    ).scalars().all()
    total = ZERO
    fulfilled = ZERO
    by_cat: dict[uuid.UUID, Decimal] = {}
    by_wbs: dict[uuid.UUID | None, Decimal] = {}
    for c in rows:
        total = q2(total + c.commitment_amount)
        fulfilled = q2(fulfilled + c.fulfilled_amount)
        by_cat[c.cost_category_id] = q2(by_cat.get(c.cost_category_id, ZERO) + c.commitment_amount)
        by_wbs[c.wbs_node_id] = q2(by_wbs.get(c.wbs_node_id, ZERO) + c.commitment_amount)
    open_amount = q2(sum((q2(c.commitment_amount - c.fulfilled_amount) for c in rows if c.status == "active"), ZERO))
    return total, fulfilled, open_amount, by_cat, by_wbs


def _pending_commitment(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> Decimal:
    from app.modules.labor.models import LaborContract
    from app.modules.procurement.models import PurchaseOrder
    from app.modules.subcontract.models import Subcontract

    po = session.execute(
        select(func.coalesce(func.sum(PurchaseOrder.order_amount), 0)).where(
            PurchaseOrder.tenant_id == tenant_id, PurchaseOrder.project_id == project_id, PurchaseOrder.status == "submitted"
        )
    ).scalar_one()
    sc = session.execute(
        select(func.coalesce(func.sum(Subcontract.contract_amount), 0)).where(
            Subcontract.tenant_id == tenant_id, Subcontract.project_id == project_id, Subcontract.status == "submitted"
        )
    ).scalar_one()
    lc = session.execute(
        select(func.coalesce(func.sum(LaborContract.contract_amount), 0)).where(
            LaborContract.tenant_id == tenant_id, LaborContract.project_id == project_id, LaborContract.status == "submitted"
        )
    ).scalar_one()
    return q2(Decimal(po) + Decimal(sc) + Decimal(lc))


def _payable_totals(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> dict[str, Decimal]:
    from app.modules.payables.models import (
        AccountPayable,
        PayableItem,
        PaymentApplication,
        PaymentApplicationItem,
        PaymentReversal,
        SupplierPayment,
    )

    total_payable = q2(Decimal(session.execute(
        select(func.coalesce(func.sum(PayableItem.amount), 0))
        .join(AccountPayable, AccountPayable.id == PayableItem.payable_id)
        .where(AccountPayable.tenant_id == tenant_id, AccountPayable.project_id == project_id, AccountPayable.status != "cancelled", PayableItem.status != "cancelled")
    ).scalar_one()))
    paid = q2(Decimal(session.execute(
        select(func.coalesce(func.sum(SupplierPayment.amount - SupplierPayment.reversed_amount), 0)).where(
            SupplierPayment.tenant_id == tenant_id, SupplierPayment.project_id == project_id
        )
    ).scalar_one()))
    applied = q2(Decimal(session.execute(
        select(func.coalesce(func.sum(PaymentApplicationItem.applied_amount), 0))
        .join(PaymentApplication, PaymentApplication.id == PaymentApplicationItem.application_id)
        .where(PaymentApplication.tenant_id == tenant_id, PaymentApplication.project_id == project_id, PaymentApplication.status.in_(("submitted", "approved")))
    ).scalar_one()))
    approved = q2(Decimal(session.execute(
        select(func.coalesce(func.sum(PaymentApplicationItem.approved_amount), 0))
        .join(PaymentApplication, PaymentApplication.id == PaymentApplicationItem.application_id)
        .where(PaymentApplication.tenant_id == tenant_id, PaymentApplication.project_id == project_id, PaymentApplication.status == "approved")
    ).scalar_one()))
    reversal_sum = q2(Decimal(session.execute(
        select(func.coalesce(func.sum(PaymentReversal.amount), 0)).where(
            PaymentReversal.tenant_id == tenant_id, PaymentReversal.project_id == project_id
        )
    ).scalar_one()))
    gross_paid = q2(paid + reversal_sum)
    return {
        "total_payable": total_payable,
        "paid_amount": paid,
        "gross_paid_amount": gross_paid,
        "reversal_amount": reversal_sum,
        "unpaid_amount": q2(total_payable - paid),
        "applied_amount": applied,
        "approved_amount": approved,
        "approved_unpaid_amount": q2(max(approved - paid, ZERO)),
    }


def four_quadrants(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    cost_category_id: uuid.UUID | None = None,
    wbs_node_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    group_by: str | None = None,
) -> dict[str, Any]:
    if group_by not in (None, "", "category", "wbs"):
        raise ValidationError("group_by must be category or wbs", code="invalid_group_by")
    budget_total, budget_by_cat, budget_by_wbs = effective_budget_totals(
        session, tenant_id, project_id, cost_category_id=cost_category_id, wbs_node_id=wbs_node_id
    )
    business_actual, actual_by_cat, actual_by_wbs, legacy = _actual_by_dimension(session, tenant_id, project_id, date_from, date_to)
    if cost_category_id is not None:
        actual_by_cat = {k: v for k, v in actual_by_cat.items() if k == cost_category_id}
        budget_by_cat = {k: v for k, v in budget_by_cat.items() if k == cost_category_id}
    if wbs_node_id is not None:
        actual_by_wbs = {k: v for k, v in actual_by_wbs.items() if k == wbs_node_id}
        budget_by_wbs = {k: v for k, v in budget_by_wbs.items() if k == wbs_node_id}
    actual_total = q2(business_actual + legacy)
    cat_filtered_actual = actual_total
    if cost_category_id is not None:
        cat_filtered_actual = q2(actual_by_cat.get(cost_category_id, ZERO))
    wbs_filtered_actual = actual_total
    if wbs_node_id is not None:
        wbs_filtered_actual = q2(actual_by_wbs.get(wbs_node_id, ZERO))
    if cost_category_id is not None and wbs_node_id is None:
        actual_total = cat_filtered_actual
    if wbs_node_id is not None and cost_category_id is None:
        actual_total = wbs_filtered_actual
    if cost_category_id is not None and wbs_node_id is not None:
        # combined dimension: iterate entries for precision
        combined = ZERO
        entries_stmt = select(CostEntry).where(
            CostEntry.tenant_id == tenant_id, CostEntry.project_id == project_id,
            CostEntry.cost_category_id == cost_category_id, CostEntry.wbs_node_id == wbs_node_id,
        )
        if date_from:
            entries_stmt = entries_stmt.where(CostEntry.occurred_at >= date_from)
        if date_to:
            entries_stmt = entries_stmt.where(CostEntry.occurred_at <= date_to)
        for e in session.execute(entries_stmt).scalars().all():
            combined = q2(combined + (e.amount if e.entry_type == "actual" else -e.amount))
        if wbs_node_id is None:
            combined = q2(combined + legacy)
        actual_total = combined
    commitment_total, fulfilled, open_commitment, cs_by_cat, cs_by_wbs = _commitment_totals(session, tenant_id, project_id)
    if cost_category_id is not None:
        cs_by_cat = {k: v for k, v in cs_by_cat.items() if k == cost_category_id}
    if wbs_node_id is not None:
        cs_by_wbs = {k: v for k, v in cs_by_wbs.items() if k == wbs_node_id}
    pending = _pending_commitment(session, tenant_id, project_id)
    payable = _payable_totals(session, tenant_id, project_id)
    budget_amount_for_compare = budget_total
    result: dict[str, Any] = {
        "project_id": str(project_id),
        "currency": "CNY",
        "budget_amount": str(q2(budget_amount_for_compare)),
        "pending_commitment_amount": str(pending),
        "commitment_amount": str(commitment_total),
        "fulfilled_commitment_amount": str(fulfilled),
        "open_commitment_amount": str(open_commitment),
        "actual_amount": str(actual_total),
        "business_actual_amount": str(q2(business_actual)) if (cost_category_id is None and wbs_node_id is None) else str(actual_total),
        "legacy_manual_actual_amount": str(legacy),
        "paid_amount": str(payable["paid_amount"]),
        "budget_remaining": str(q2(budget_amount_for_compare - actual_total)),
        "commitment_over_budget": commitment_total > budget_amount_for_compare,
        "actual_over_budget": actual_total > budget_amount_for_compare,
        "unpaid_amount": str(payable["unpaid_amount"]),
        "payable_total_amount": str(payable["total_payable"]),
        "applied_payment_amount": str(payable["applied_amount"]),
        "approved_payment_amount": str(payable["approved_amount"]),
        "approved_unpaid_amount": str(payable["approved_unpaid_amount"]),
        "payable_unpaid_amount": str(payable["unpaid_amount"]),
        "reversal_amount": str(payable["reversal_amount"]),
        "generated_at": datetime.now(UTC).isoformat(),
    }
    cats = _cat_map(session, tenant_id)
    wbs = _wbs_map(session, tenant_id, project_id)
    if group_by == "category":
        keys = set(budget_by_cat) | set(actual_by_cat) | set(cs_by_cat)
        rows = []
        for k in sorted(keys, key=str):
            code, name = cats.get(k, ("", ""))
            b = budget_by_cat.get(k, ZERO)
            c = cs_by_cat.get(k, ZERO)
            a = actual_by_cat.get(k, ZERO)
            rows.append({
                "cost_category_id": str(k), "code": code, "name": name,
                "budget_amount": str(q2(b)), "commitment_amount": str(q2(c)),
                "actual_amount": str(q2(a)),
                "budget_remaining": str(q2(b - a)),
                "actual_over_budget": a > b,
            })
        result["by_category"] = rows
    elif group_by == "wbs":
        wbs_keys: set[uuid.UUID | None] = set(budget_by_wbs) | set(actual_by_wbs) | set(cs_by_wbs)
        wbs_rows: list[dict[str, Any]] = []
        for wk in sorted(wbs_keys, key=lambda x: str(x)):
            wcode, wname = wbs.get(wk, ("UNALLOCATED", "未分配")) if wk is not None else ("UNALLOCATED", "未分配")
            wb = budget_by_wbs.get(wk, ZERO)
            wc = cs_by_wbs.get(wk, ZERO)
            wa = actual_by_wbs.get(wk, ZERO)
            wbs_rows.append({
                "wbs_node_id": str(wk) if wk else None, "code": wcode, "name": wname,
                "budget_amount": str(q2(wb)), "commitment_amount": str(q2(wc)),
                "actual_amount": str(q2(wa)),
                "budget_remaining": str(q2(wb - wa)),
                "actual_over_budget": wa > wb,
            })
        result["by_wbs"] = wbs_rows
    return result


def ledger_detail(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, quadrant: str, params: PageParams
) -> tuple[list[dict[str, Any]], int]:
    if quadrant == "budget":
        from app.modules.budget.models import ProjectBudget, ProjectBudgetItem

        budget = session.execute(select(ProjectBudget).where(ProjectBudget.tenant_id == tenant_id, ProjectBudget.project_id == project_id)).scalar_one_or_none()
        if budget is None or budget.effective_version_id is None:
            return [], 0
        bstmt = select(ProjectBudgetItem).where(ProjectBudgetItem.version_id == budget.effective_version_id)
        btotal = session.execute(select(func.count()).select_from(bstmt.subquery())).scalar_one()
        brows = session.execute(bstmt.order_by(ProjectBudgetItem.line_no).offset(params.offset).limit(params.limit)).scalars().all()
        return [{"id": str(r.id), "name": r.name, "cost_category_id": str(r.cost_category_id), "wbs_node_id": str(r.wbs_node_id) if r.wbs_node_id else None, "quantity": str(r.quantity), "unit_price": str(r.unit_price), "amount": str(r.amount)} for r in brows], int(btotal)
    if quadrant == "commitment":
        cstmt = select(CostCommitment).where(CostCommitment.tenant_id == tenant_id, CostCommitment.project_id == project_id, CostCommitment.status.in_(("active", "closed")))
        ctotal = session.execute(select(func.count()).select_from(cstmt.subquery())).scalar_one()
        crows = session.execute(cstmt.order_by(CostCommitment.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
        return [{"id": str(r.id), "source_domain": r.source_domain, "source_id": str(r.source_id), "source_line_id": str(r.source_line_id), "commitment_amount": str(r.commitment_amount), "fulfilled_amount": str(r.fulfilled_amount), "status": r.status, "wbs_node_id": str(r.wbs_node_id) if r.wbs_node_id else None} for r in crows], int(ctotal)
    if quadrant == "actual":
        estmt = select(CostEntry).where(CostEntry.tenant_id == tenant_id, CostEntry.project_id == project_id)
        etotal = session.execute(select(func.count()).select_from(estmt.subquery())).scalar_one()
        erows = session.execute(estmt.order_by(CostEntry.occurred_at.desc(), CostEntry.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
        items = [{"id": str(r.id), "entry_no": r.entry_no, "entry_type": r.entry_type, "source_domain": r.source_domain, "source_id": str(r.source_id), "source_line_id": str(r.source_line_id), "cost_category_id": str(r.cost_category_id), "wbs_node_id": str(r.wbs_node_id) if r.wbs_node_id else None, "amount": str(r.amount), "occurred_at": str(r.occurred_at), "reverses_entry_id": str(r.reverses_entry_id) if r.reverses_entry_id else None} for r in erows]
        return items, int(etotal)
    if quadrant == "paid":
        from app.modules.payables.models import SupplierPayment

        pstmt = select(SupplierPayment).where(SupplierPayment.tenant_id == tenant_id, SupplierPayment.project_id == project_id)
        ptotal = session.execute(select(func.count()).select_from(pstmt.subquery())).scalar_one()
        prows = session.execute(pstmt.order_by(SupplierPayment.paid_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
        return [{"id": str(r.id), "payment_no": r.payment_no, "application_id": str(r.application_id), "amount": str(r.amount), "reversed_amount": str(r.reversed_amount), "net_amount": str(q2(r.amount - r.reversed_amount)), "paid_at": str(r.paid_at), "status": r.status} for r in prows], int(ptotal)
    if quadrant == "legacy_manual":
        legacy_stmt = select(ProjectCostRecord).where(ProjectCostRecord.tenant_id == tenant_id, ProjectCostRecord.project_id == project_id, ProjectCostRecord.status == "confirmed")
        ltotal = session.execute(select(func.count()).select_from(legacy_stmt.subquery())).scalar_one()
        lrows = session.execute(legacy_stmt.order_by(ProjectCostRecord.occurred_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
        return [{"id": str(r.id), "cost_no": r.cost_no, "cost_name": r.cost_name, "amount": str(r.amount), "occurred_at": str(r.occurred_at), "cost_category_id": str(r.cost_category_id)} for r in lrows], int(ltotal)
    raise ValidationError("Unknown quadrant", code="invalid_quadrant")


# --- reconciliation --------------------------------------------------------


def _issue(session: Session, run: CostReconciliationRun, check_code: str, *, expected: Decimal | None = None, actual: Decimal | None = None, source_domain: str | None = None, source_id: uuid.UUID | None = None, details: dict[str, Any] | None = None, severity: str = "error") -> None:
    diff = None
    if expected is not None and actual is not None:
        diff = q2(actual - expected)
    session.add(CostReconciliationIssue(
        tenant_id=run.tenant_id, project_id=run.project_id, run_id=run.id,
        check_code=check_code, severity=severity, source_domain=source_domain,
        source_id=source_id, expected_amount=expected, actual_amount=actual,
        difference_amount=diff, details=details or {}, status="open",
    ))


def _close(expected: Decimal, actual: Decimal) -> bool:
    return q2(expected) == q2(actual)


def _run_checks(session: Session, run: CostReconciliationRun) -> int:
    from app.modules.labor.models import (
        LaborContractItem,
        LaborSettlement,
        LaborSettlementItem,
    )
    from app.modules.materials.models import (
        MaterialIssue,
        MaterialIssueItem,
        MaterialReceipt,
        MaterialStockBalance,
        MaterialStockTransaction,
    )
    from app.modules.payables.models import (
        AccountPayable,
        PayableItem,
        PaymentReversalItem,
        SupplierPayment,
        SupplierPaymentItem,
    )
    from app.modules.procurement.models import (
        PurchaseOrder,
        PurchaseOrderItem,
        PurchaseReceipt,
        PurchaseReceiptItem,
    )
    from app.modules.subcontract.models import (
        SubcontractItem,
        SubcontractMeasurement,
        SubcontractMeasurementItem,
        SubcontractSettlement,
        SubcontractSettlementItem,
    )

    tenant_id, project_id = run.tenant_id, run.project_id
    issue_count = 0

    def _add(check_code: str, **kwargs: Any) -> None:
        nonlocal issue_count
        issue_count += 1
        _issue(session, run, check_code, **kwargs)

    # PO_RECEIPT: order items received qty == sum posted receipt items
    orders = session.execute(select(PurchaseOrder).where(PurchaseOrder.tenant_id == tenant_id, PurchaseOrder.project_id == project_id)).scalars().all()
    for order in orders:
        oitems = session.execute(select(PurchaseOrderItem).where(PurchaseOrderItem.order_id == order.id)).scalars().all()
        for oi in oitems:
            receipt_rows = session.execute(
                select(PurchaseReceiptItem)
                .join(PurchaseReceipt, PurchaseReceipt.id == PurchaseReceiptItem.receipt_id)
                .where(PurchaseReceiptItem.order_item_id == oi.id, PurchaseReceipt.tenant_id == tenant_id, PurchaseReceipt.project_id == project_id)
            ).scalars().all()
            posted_received = sum((r.quantity for r in receipt_rows if _receipt_status(session, r.receipt_id) == "posted"), ZERO)
            returned = sum((r.returned_quantity for r in receipt_rows), ZERO)
            expected_net = q4(posted_received - returned)
            if q4(oi.received_quantity) != expected_net:
                _add("PO_RECEIPT", expected=Decimal(expected_net), actual=Decimal(oi.received_quantity), source_domain="purchase_order_item", source_id=oi.id, details={"order_item_id": str(oi.id)})

    # RECEIPT_STOCK: receipt qty - returned == material receipt qty (for posted receipts)
    receipts = session.execute(select(PurchaseReceipt).where(PurchaseReceipt.tenant_id == tenant_id, PurchaseReceipt.project_id == project_id)).scalars().all()
    for receipt in receipts:
        ritems = session.execute(select(PurchaseReceiptItem).where(PurchaseReceiptItem.receipt_id == receipt.id)).scalars().all()
        for ri in ritems:
            mrs = session.execute(select(MaterialReceipt).where(MaterialReceipt.tenant_id == tenant_id, MaterialReceipt.purchase_receipt_item_id == ri.id)).scalars().all()
            stocked = sum((m.quantity for m in mrs), ZERO)
            if receipt.status == "posted":
                expected = q4(ri.quantity - ri.returned_quantity)
                if q4(stocked) != expected:
                    _add("RECEIPT_STOCK", expected=Decimal(expected), actual=Decimal(stocked), source_domain="purchase_receipt_item", source_id=ri.id, details={"receipt_id": str(receipt.id)})
            else:
                if stocked != 0:
                    # reversed receipts' material receipts remain as historical records but stock-out should match
                    out_qty = session.execute(
                        select(func.coalesce(func.sum(MaterialStockTransaction.quantity), 0)).where(
                            MaterialStockTransaction.tenant_id == tenant_id,
                            MaterialStockTransaction.source_domain == "purchase_return",
                            MaterialStockTransaction.source_id == receipt.id,
                        )
                    ).scalar_one()
                    if q4(Decimal(out_qty)) != q4(stocked):
                        _add("RECEIPT_STOCK", expected=Decimal(stocked), actual=Decimal(out_qty), source_domain="purchase_receipt_item", source_id=ri.id, severity="warning")

    # STOCK_LEDGER: balances == sum transactions; non-negative
    balances = session.execute(select(MaterialStockBalance).where(MaterialStockBalance.tenant_id == tenant_id, MaterialStockBalance.project_id == project_id)).scalars().all()
    for bal in balances:
        txns = session.execute(select(MaterialStockTransaction).where(MaterialStockTransaction.tenant_id == tenant_id, MaterialStockTransaction.warehouse_id == bal.warehouse_id, MaterialStockTransaction.material_id == bal.material_id)).scalars().all()
        qty = ZERO
        value = ZERO
        for t in txns:
            if t.direction == "IN":
                qty = q4(qty + t.quantity)
                value = q2(value + t.amount)
            else:
                qty = q4(qty - t.quantity)
                value = q2(value - t.amount)
        if qty != q4(bal.quantity_on_hand) or q2(value) != q2(bal.total_value):
            _add("STOCK_LEDGER", expected=Decimal(qty), actual=Decimal(bal.quantity_on_hand), source_domain="material_stock_balance", source_id=bal.id, details={"material_id": str(bal.material_id), "warehouse_id": str(bal.warehouse_id), "value_expected": str(value), "value_actual": str(bal.total_value)})
        if bal.quantity_on_hand < 0:
            _add("STOCK_LEDGER", expected=Decimal("0"), actual=Decimal(bal.quantity_on_hand), source_domain="material_stock_balance", source_id=bal.id, severity="error", details={"negative_stock": True})

    # ISSUE_COST: material issues amounts match cost_entries (actual - reversals)
    issues = session.execute(select(MaterialIssue).where(MaterialIssue.tenant_id == tenant_id, MaterialIssue.project_id == project_id)).scalars().all()
    for issue in issues:
        iitems = session.execute(select(MaterialIssueItem).where(MaterialIssueItem.issue_id == issue.id)).scalars().all()
        issue_total = q2(sum((i.amount for i in iitems), ZERO))
        returns_total = q2(sum((i.returned_quantity * i.unit_cost for i in iitems), ZERO))
        # cost entries net for this source: actual entries (positive) and reversals (negative)
        entries = session.execute(
            select(CostEntry).where(
                CostEntry.tenant_id == tenant_id,
                CostEntry.project_id == project_id,
                CostEntry.source_domain.in_(("material_issue", "material_return")),
            )
        ).scalars().all()
        # compute entries tied to this issue: issue entries source_id=issue.id + reversals whose reverses_entry_id belongs to issue entries
        issue_entry_ids = {e.id for e in entries if e.entry_type == "actual" and e.source_id == issue.id}
        reversal_total = q2(sum((e.amount for e in entries if e.entry_type == "reversal" and e.reverses_entry_id in issue_entry_ids), ZERO))
        expected_net = q2(issue_total - returns_total)
        actual_net = q2(issue_total - reversal_total)
        if issue_total and not _close(q2(issue_total - reversal_total), expected_net):
            _add("ISSUE_COST", expected=expected_net, actual=actual_net, source_domain="material_issue", source_id=issue.id)

    # SUBCONTRACT_SETTLE: confirmed measurements, no duplicate settlement
    subs = session.execute(select(SubcontractItem).where(SubcontractItem.tenant_id == tenant_id, SubcontractItem.project_id == project_id)).scalars().all()
    for ci in subs:
        confirmed = session.execute(
            select(func.coalesce(func.sum(SubcontractMeasurementItem.quantity), 0))
            .join(SubcontractMeasurement, SubcontractMeasurement.id == SubcontractMeasurementItem.measurement_id)
            .where(SubcontractMeasurementItem.subcontract_item_id == ci.id, SubcontractMeasurement.status == "confirmed")
        ).scalar_one()
        if q4(Decimal(confirmed)) != q4(ci.confirmed_quantity):
            _add("SUBCONTRACT_SETTLE", expected=Decimal(confirmed), actual=Decimal(ci.confirmed_quantity), source_domain="subcontract_item", source_id=ci.id)
        settled = session.execute(
            select(func.coalesce(func.sum(SubcontractSettlementItem.quantity), 0))
            .join(SubcontractSettlement, SubcontractSettlement.id == SubcontractSettlementItem.settlement_id)
            .where(SubcontractSettlementItem.subcontract_item_id == ci.id, SubcontractSettlement.status == "confirmed")
        ).scalar_one()
        if q4(Decimal(settled)) != q4(ci.settled_quantity):
            _add("SUBCONTRACT_SETTLE", expected=Decimal(settled), actual=Decimal(ci.settled_quantity), source_domain="subcontract_item", source_id=ci.id)
    dups = session.execute(
        select(SubcontractSettlementItem.measurement_item_id, func.count())
        .group_by(SubcontractSettlementItem.measurement_item_id)
        .having(func.count() > 1)
    ).all()
    for mid, cnt in dups:
        _add("SUBCONTRACT_SETTLE", expected=Decimal("1"), actual=Decimal(cnt), source_domain="subcontract_measurement_item", source_id=mid, details={"duplicate_settlement": True})

    # LABOR_SETTLE: settled qty == confirmed settlement items; work records unique
    lab_items = session.execute(select(LaborContractItem).where(LaborContractItem.tenant_id == tenant_id, LaborContractItem.project_id == project_id)).scalars().all()
    for li in lab_items:
        settled = session.execute(
            select(func.coalesce(func.sum(LaborSettlementItem.quantity), 0))
            .join(LaborSettlement, LaborSettlement.id == LaborSettlementItem.settlement_id)
            .where(LaborSettlementItem.contract_item_id == li.id, LaborSettlement.status == "confirmed")
        ).scalar_one()
        if q4(Decimal(settled)) != q4(li.settled_quantity):
            _add("LABOR_SETTLE", expected=Decimal(settled), actual=Decimal(li.settled_quantity), source_domain="labor_contract_item", source_id=li.id)
    dup_labor = session.execute(
        select(LaborSettlementItem.source_kind, LaborSettlementItem.source_id, func.count())
        .group_by(LaborSettlementItem.source_kind, LaborSettlementItem.source_id)
        .having(func.count() > 1)
    ).all()
    for kind, sid, cnt in dup_labor:
        _add("LABOR_SETTLE", expected=Decimal("1"), actual=Decimal(cnt), source_domain=f"labor_{kind}", source_id=sid, details={"duplicate_settlement": True})

    # SETTLE_PAYABLE: payable total matches source confirmed amounts
    payables = session.execute(select(AccountPayable).where(AccountPayable.tenant_id == tenant_id, AccountPayable.project_id == project_id, AccountPayable.status != "cancelled")).scalars().all()
    for p in payables:
        items = session.execute(select(PayableItem).where(PayableItem.payable_id == p.id)).scalars().all()
        item_sum = q2(sum((i.amount for i in items), ZERO))
        if item_sum != q2(p.total_amount):
            _add("SETTLE_PAYABLE", expected=q2(p.total_amount), actual=item_sum, source_domain="account_payable", source_id=p.id)
        if p.source_domain == "purchase_receipt":
            src_receipt = session.execute(select(PurchaseReceipt).where(PurchaseReceipt.id == p.source_id)).scalar_one_or_none()
            if src_receipt is not None:
                ritems = session.execute(select(PurchaseReceiptItem).where(PurchaseReceiptItem.receipt_id == src_receipt.id)).scalars().all()
                expected = q2(sum((q2((ri.quantity - ri.returned_quantity) * ri.unit_price) for ri in ritems), ZERO))
                if not _close(expected, p.total_amount):
                    _add("SETTLE_PAYABLE", expected=expected, actual=q2(p.total_amount), source_domain="purchase_receipt", source_id=src_receipt.id)
        elif p.source_domain == "subcontract_settlement":
            s = session.execute(select(SubcontractSettlement).where(SubcontractSettlement.id == p.source_id)).scalar_one_or_none()
            if s is not None and not _close(s.settlement_amount, p.total_amount):
                _add("SETTLE_PAYABLE", expected=s.settlement_amount, actual=q2(p.total_amount), source_domain="subcontract_settlement", source_id=s.id)
        elif p.source_domain == "labor_settlement":
            s2 = session.execute(select(LaborSettlement).where(LaborSettlement.id == p.source_id)).scalar_one_or_none()
            if s2 is not None and not _close(s2.settlement_amount, p.total_amount):
                _add("SETTLE_PAYABLE", expected=s2.settlement_amount, actual=q2(p.total_amount), source_domain="labor_settlement", source_id=s2.id)

    # PAYABLE_PAYMENT: item paid_amount == sum payment items net reversals; head totals
    pitems = session.execute(
        select(PayableItem).join(AccountPayable, AccountPayable.id == PayableItem.payable_id).where(AccountPayable.tenant_id == tenant_id, AccountPayable.project_id == project_id)
    ).scalars().all()
    for pi in pitems:
        net = session.execute(
            select(func.coalesce(func.sum(SupplierPaymentItem.amount - SupplierPaymentItem.reversed_amount), 0))
            .join(SupplierPayment, SupplierPayment.id == SupplierPaymentItem.payment_id)
            .where(SupplierPaymentItem.payable_item_id == pi.id, SupplierPayment.tenant_id == tenant_id)
        ).scalar_one()
        if q2(Decimal(net)) != q2(pi.paid_amount):
            _add("PAYABLE_PAYMENT", expected=Decimal(net), actual=Decimal(pi.paid_amount), source_domain="payable_item", source_id=pi.id)
    for p in payables:
        if q2(p.paid_amount) > q2(p.total_amount):
            _add("PAYABLE_PAYMENT", expected=q2(p.total_amount), actual=q2(p.paid_amount), source_domain="account_payable", source_id=p.id, details={"over_paid": True})
        item_paid = q2(Decimal(session.execute(select(func.coalesce(func.sum(PayableItem.paid_amount), 0)).where(PayableItem.payable_id == p.id)).scalar_one()))
        if item_paid != q2(p.paid_amount):
            _add("PAYABLE_PAYMENT", expected=item_paid, actual=q2(p.paid_amount), source_domain="account_payable", source_id=p.id)
    # supplier payment head amount == sum items, reversed <= amount
    payments = session.execute(select(SupplierPayment).where(SupplierPayment.tenant_id == tenant_id, SupplierPayment.project_id == project_id)).scalars().all()
    for pay in payments:
        item_sum = q2(Decimal(session.execute(select(func.coalesce(func.sum(SupplierPaymentItem.amount), 0)).where(SupplierPaymentItem.payment_id == pay.id)).scalar_one()))
        if item_sum != q2(pay.amount):
            _add("PAYABLE_PAYMENT", expected=item_sum, actual=q2(pay.amount), source_domain="supplier_payment", source_id=pay.id)
        if pay.reversed_amount > pay.amount:
            _add("PAYABLE_PAYMENT", expected=q2(pay.amount), actual=q2(pay.reversed_amount), source_domain="supplier_payment", source_id=pay.id, details={"over_reversed": True})
        r_total = q2(Decimal(session.execute(select(func.coalesce(func.sum(PaymentReversalItem.amount), 0)).where(PaymentReversalItem.payment_item_id.in_(select(SupplierPaymentItem.id).where(SupplierPaymentItem.payment_id == pay.id)))).scalar_one()))
        if r_total != q2(pay.reversed_amount):
            _add("PAYABLE_PAYMENT", expected=r_total, actual=q2(pay.reversed_amount), source_domain="supplier_payment", source_id=pay.id)

    # QUADRANT_SOURCE: cost commitments fulfilled <= commitment; entries sum matches source amounts roughly
    commitments = session.execute(select(CostCommitment).where(CostCommitment.tenant_id == tenant_id, CostCommitment.project_id == project_id, CostCommitment.status.in_(("active", "closed")))).scalars().all()
    for c in commitments:
        if q2(c.fulfilled_amount) > q2(c.commitment_amount):
            _add("QUADRANT_SOURCE", expected=q2(c.commitment_amount), actual=q2(c.fulfilled_amount), source_domain="cost_commitment", source_id=c.id)
    # LEGACY_COST_OVERLAP: legacy confirmed records should not share source domain with new cost entries
    legacy_rows = session.execute(select(ProjectCostRecord).where(ProjectCostRecord.tenant_id == tenant_id, ProjectCostRecord.project_id == project_id, ProjectCostRecord.status == "confirmed")).scalars().all()
    for r in legacy_rows:
        if r.source_type in ("material_issue", "subcontract_settlement", "labor_settlement", "purchase_order", "purchase_receipt"):
            _add("LEGACY_COST_OVERLAP", source_domain="project_cost_record", source_id=r.id, details={"source_type": r.source_type}, severity="warning")

    # SUBTOTAL summary
    actual_business, _, _, legacy = _actual_by_dimension(session, tenant_id, project_id, None, None)
    summary = {
        "checks": ["PO_RECEIPT", "RECEIPT_STOCK", "STOCK_LEDGER", "ISSUE_COST", "SUBCONTRACT_SETTLE", "LABOR_SETTLE", "SETTLE_PAYABLE", "PAYABLE_PAYMENT", "QUADRANT_SOURCE", "LEGACY_COST_OVERLAP"],
        "issue_count": issue_count,
        "actual_business": str(actual_business),
        "legacy_manual": str(legacy),
    }
    run.summary = summary
    return issue_count


def _receipt_status(session: Session, receipt_id: uuid.UUID) -> str:
    from app.modules.procurement.models import PurchaseReceipt

    return session.execute(select(PurchaseReceipt.status).where(PurchaseReceipt.id == receipt_id)).scalar_one_or_none() or "unknown"


def run_reconciliation(session: Session, principal: Principal, project_id: uuid.UUID) -> dict[str, Any]:
    run = CostReconciliationRun(
        tenant_id=principal.tenant_id, project_id=project_id,
        run_no=f"REC-{uuid.uuid4().hex[:12].upper()}", status="running",
        summary={}, created_by=principal.user_id,
    )
    session.add(run)
    session.flush()
    issue_count = _run_checks(session, run)
    now = datetime.now(UTC)
    run.status = "completed"
    run.finished_at = now
    session.flush()
    audit(session, principal, "cost.reconciled", "cost_reconciliation_run", run.id, {"run_no": run.run_no, "issue_count": issue_count, "summary": run.summary})
    out = {
        "id": str(run.id), "project_id": str(project_id), "run_no": run.run_no,
        "status": run.status, "summary": run.summary, "created_at": now.isoformat(),
        "created_by": str(principal.user_id), "finished_at": now.isoformat(),
    }
    session.commit()
    return out


def list_reconciliation_runs(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams) -> tuple[list[dict[str, Any]], int]:
    stmt = select(CostReconciliationRun).where(CostReconciliationRun.tenant_id == tenant_id, CostReconciliationRun.project_id == project_id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(CostReconciliationRun.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [{"id": str(r.id), "project_id": str(r.project_id), "run_no": r.run_no, "status": r.status, "summary": r.summary, "created_at": r.created_at.isoformat(), "created_by": str(r.created_by) if r.created_by else None, "finished_at": r.finished_at.isoformat() if r.finished_at else None} for r in rows], int(total)


def get_reconciliation_run(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, run_id: uuid.UUID) -> dict[str, Any]:
    run = session.execute(select(CostReconciliationRun).where(CostReconciliationRun.id == run_id, CostReconciliationRun.tenant_id == tenant_id, CostReconciliationRun.project_id == project_id)).scalar_one_or_none()
    if run is None:
        raise NotFoundError("Reconciliation run not found")
    issues = session.execute(select(CostReconciliationIssue).where(CostReconciliationIssue.run_id == run.id).order_by(CostReconciliationIssue.created_at)).scalars().all()
    return {
        "id": str(run.id), "project_id": str(run.project_id), "run_no": run.run_no, "status": run.status,
        "summary": run.summary,
        "issues": [{"id": str(i.id), "check_code": i.check_code, "severity": i.severity, "source_domain": i.source_domain, "source_id": str(i.source_id) if i.source_id else None, "expected_amount": str(i.expected_amount) if i.expected_amount is not None else None, "actual_amount": str(i.actual_amount) if i.actual_amount is not None else None, "difference_amount": str(i.difference_amount) if i.difference_amount is not None else None, "details": i.details, "status": i.status, "resolution_note": i.resolution_note} for i in issues],
    }


def resolve_issue(session: Session, principal: Principal, project_id: uuid.UUID, issue_id: uuid.UUID, *, action: str, note: str) -> dict[str, Any]:
    if action not in ("resolve", "ignore"):
        raise ValidationError("action must be resolve or ignore", code="invalid_action")
    issue = session.execute(select(CostReconciliationIssue).where(CostReconciliationIssue.id == issue_id, CostReconciliationIssue.tenant_id == principal.tenant_id, CostReconciliationIssue.project_id == project_id).with_for_update()).scalar_one_or_none()
    if issue is None:
        raise NotFoundError("Reconciliation issue not found")
    if issue.status != "open":
        raise ConflictError("Issue already handled", code="invalid_status")
    issue.status = "resolved" if action == "resolve" else "ignored"
    issue.resolution_note = note
    issue.resolved_by = principal.user_id
    issue.resolved_at = datetime.now(UTC)
    audit(session, principal, "cost.reconciled", "cost_reconciliation_issue", issue.id, {"action": action, "note": note, "check_code": issue.check_code})
    session.flush()
    out = {"id": str(issue.id), "status": issue.status, "resolution_note": issue.resolution_note}
    session.commit()
    return out


def reconciliation_issues(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams, *, status_filter: str | None = None) -> tuple[list[dict[str, Any]], int]:
    stmt = select(CostReconciliationIssue).where(CostReconciliationIssue.tenant_id == tenant_id, CostReconciliationIssue.project_id == project_id)
    if status_filter:
        stmt = stmt.where(CostReconciliationIssue.status == status_filter)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(CostReconciliationIssue.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [{"id": str(i.id), "run_id": str(i.run_id), "check_code": i.check_code, "severity": i.severity, "source_domain": i.source_domain, "source_id": str(i.source_id) if i.source_id else None, "expected_amount": str(i.expected_amount) if i.expected_amount is not None else None, "actual_amount": str(i.actual_amount) if i.actual_amount is not None else None, "difference_amount": str(i.difference_amount) if i.difference_amount is not None else None, "details": i.details, "status": i.status, "resolution_note": i.resolution_note} for i in rows], int(total)
