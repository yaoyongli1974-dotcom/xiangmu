"""Unified accounts payable, payment application, supplier payment and reversal."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.pagination import PageParams
from app.core.tenant_dependencies import Principal
from app.modules.payables.models import (
    AccountPayable,
    PayableItem,
    PaymentApplication,
    PaymentApplicationItem,
    PaymentReversal,
    PaymentReversalItem,
    SupplierPayment,
    SupplierPaymentItem,
)
from app.modules.payables.schemas import (
    AgingBucket,
    AgingOut,
    ApplicationCreate,
    ApplicationItemOut,
    ApplicationOut,
    PayableDetailOut,
    PayableItemOut,
    PayableOut,
    PayableSummaryOut,
    PaymentCreate,
    PaymentItemOut,
    PaymentOut,
    ReversalCreate,
    ReversalOut,
    ReviewRequest,
)
from app.modules.v010_common import (
    ZERO,
    audit,
    check_idempotency,
    fingerprint,
    forbid_self_review,
    q2,
)


def _now() -> datetime:
    return datetime.now(UTC)


def _get_payable(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, payable_id: uuid.UUID) -> AccountPayable:
    row = session.execute(
        select(AccountPayable).where(
            AccountPayable.id == payable_id,
            AccountPayable.tenant_id == tenant_id,
            AccountPayable.project_id == project_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Payable not found")
    return row


def _payable_out(session: Session, row: AccountPayable) -> PayableOut:
    items = session.execute(select(PayableItem).where(PayableItem.payable_id == row.id).order_by(PayableItem.line_no)).scalars().all()
    out = PayableOut.model_validate(row)
    out.items = [PayableItemOut.model_validate(i) for i in items]
    return out


def _application_occupancy(session: Session, tenant_id: uuid.UUID, payable_item_id: uuid.UUID, exclude_application_id: uuid.UUID | None = None) -> Decimal:
    stmt = (
        select(func.coalesce(func.sum(PaymentApplicationItem.applied_amount), 0))
        .join(PaymentApplication, PaymentApplication.id == PaymentApplicationItem.application_id)
        .where(
            PaymentApplication.tenant_id == tenant_id,
            PaymentApplicationItem.payable_item_id == payable_item_id,
            PaymentApplication.status.in_(("submitted", "approved")),
        )
    )
    if exclude_application_id is not None:
        stmt = stmt.where(PaymentApplication.id != exclude_application_id)
    return q2(Decimal(session.execute(stmt).scalar_one()))


def _paid_on_item(session: Session, tenant_id: uuid.UUID, payable_item_id: uuid.UUID) -> Decimal:
    # paid_amount stored on payable item is kept in sync by payment/reversal.
    item = session.execute(select(PayableItem).where(PayableItem.id == payable_item_id, PayableItem.tenant_id == tenant_id)).scalar_one_or_none()
    if item is None:
        return ZERO
    return q2(item.paid_amount)


def create_payable(
    session: Session,
    *,
    principal: Principal,
    project_id: uuid.UUID,
    counterparty_id: uuid.UUID,
    currency: str,
    source_domain: str,
    source_id: uuid.UUID,
    source_document_no: str | None,
    cost_category_id: uuid.UUID | None,
    lines: list[dict[str, Any]],
    due_date: date,
    description: str | None = None,
) -> AccountPayable:
    existing = session.execute(
        select(AccountPayable).where(
            AccountPayable.tenant_id == principal.tenant_id,
            AccountPayable.source_domain == source_domain,
            AccountPayable.source_id == source_id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        expected = q2(sum((q2(line["amount"]) for line in lines), ZERO))
        if q2(existing.total_amount) != expected:
            raise ConflictError("Payable already generated for source with different amount", code="payable_source_conflict")
        return existing
    total = q2(sum((q2(line["amount"]) for line in lines), ZERO))
    if total <= 0:
        raise ValidationError("Payable amount must be positive", code="non_positive_payable")
    payable = AccountPayable(
        tenant_id=principal.tenant_id, project_id=project_id,
        payable_no=f"AP-{uuid.uuid4().hex[:12].upper()}",
        counterparty_id=counterparty_id, currency=currency,
        source_domain=source_domain, source_id=source_id,
        source_document_no=source_document_no, cost_category_id=cost_category_id,
        total_amount=total, paid_amount=ZERO, status="open",
        due_date=due_date, description=description, created_by=principal.user_id,
    )
    session.add(payable)
    session.flush()
    for idx, line in enumerate(lines, start=1):
        session.add(
            PayableItem(
                tenant_id=principal.tenant_id, project_id=project_id,
                payable_id=payable.id, line_no=idx,
                source_line_id=line["source_line_id"],
                description=line.get("description", ""),
                amount=q2(line["amount"]), paid_amount=ZERO,
                due_date=line.get("due_date") or due_date, status="open",
            )
        )
    session.flush()
    audit(session, principal, "payable.created", "account_payable", payable.id, {"payable_no": payable.payable_no, "source_domain": source_domain, "total_amount": str(total)})
    return payable


def list_payables(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams,
    *, status_filter: str | None = None, counterparty_id: uuid.UUID | None = None, keyword: str | None = None,
) -> tuple[list[PayableOut], int]:
    stmt = select(AccountPayable).where(AccountPayable.tenant_id == tenant_id, AccountPayable.project_id == project_id)
    if status_filter:
        stmt = stmt.where(AccountPayable.status == status_filter)
    if counterparty_id:
        stmt = stmt.where(AccountPayable.counterparty_id == counterparty_id)
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(or_(AccountPayable.payable_no.ilike(like), AccountPayable.description.ilike(like)))
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(AccountPayable.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [_payable_out(session, r) for r in rows], int(total)


def get_payable(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, payable_id: uuid.UUID) -> PayableDetailOut:
    row = _get_payable(session, tenant_id, project_id, payable_id)
    base = _payable_out(session, row)
    items = session.execute(select(PayableItem).where(PayableItem.payable_id == row.id)).scalars().all()
    applied = ZERO
    approved = ZERO
    for item in items:
        occ = _application_occupancy(session, tenant_id, item.id)
        # combined applied + approved paid? application occupancy counts submitted+approved applied.
        applied = q2(applied + occ)
        approved_rows = session.execute(
            select(func.coalesce(func.sum(PaymentApplicationItem.approved_amount), 0))
            .join(PaymentApplication, PaymentApplication.id == PaymentApplicationItem.application_id)
            .where(PaymentApplication.tenant_id == tenant_id, PaymentApplicationItem.payable_item_id == item.id, PaymentApplication.status == "approved")
        ).scalar_one()
        approved = q2(approved + Decimal(approved_rows))
    detail = PayableDetailOut.model_validate(base, from_attributes=True)
    detail.applied_amount = q2(applied)
    detail.approved_amount = q2(approved)
    detail.unpaid_amount = q2(row.total_amount - row.paid_amount)
    return detail


def cancel_payable(session: Session, principal: Principal, project_id: uuid.UUID, payable_id: uuid.UUID) -> PayableDetailOut:
    row = session.execute(
        select(AccountPayable).where(AccountPayable.id == payable_id, AccountPayable.tenant_id == principal.tenant_id, AccountPayable.project_id == project_id).with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Payable not found")
    if row.status != "open":
        raise ConflictError("Only open payables can be cancelled", code="invalid_status")
    if q2(row.paid_amount) > 0:
        raise ConflictError("Payable has payments", code="payable_has_payments")
    occ = session.execute(
        select(func.coalesce(func.sum(PaymentApplicationItem.applied_amount), 0))
        .join(PaymentApplication, PaymentApplication.id == PaymentApplicationItem.application_id)
        .join(PayableItem, PayableItem.id == PaymentApplicationItem.payable_item_id)
        .where(PayableItem.payable_id == row.id, PaymentApplication.status.in_(("submitted", "approved")))
    ).scalar_one()
    if Decimal(occ) > 0:
        raise ConflictError("Payable has active payment applications", code="payable_has_applications")
    row.status = "cancelled"
    for item in session.execute(select(PayableItem).where(PayableItem.payable_id == row.id)).scalars():
        item.status = "cancelled"
    audit(session, principal, "payable.cancelled", "account_payable", row.id, {"payable_no": row.payable_no})
    session.flush()
    out = get_payable(session, principal.tenant_id, project_id, payable_id)
    session.commit()
    return out


# --- applications ----------------------------------------------------------


def _application_out(session: Session, app: PaymentApplication) -> ApplicationOut:
    items = session.execute(select(PaymentApplicationItem).where(PaymentApplicationItem.application_id == app.id).order_by(PaymentApplicationItem.line_no)).scalars().all()
    out_items: list[ApplicationItemOut] = []
    for i in items:
        paid_on_item = _paid_on_item(session, app.tenant_id, i.payable_item_id)
        oi = ApplicationItemOut.model_validate(i)
        oi.paid_amount = paid_on_item
        out_items.append(oi)
    out = ApplicationOut.model_validate(app)
    out.items = out_items
    # paid amount allocated to this application: sum of payments on its items bounded by approved amount
    payments_total = session.execute(
        select(func.coalesce(func.sum(SupplierPayment.amount - SupplierPayment.reversed_amount), 0))
        .where(SupplierPayment.application_id == app.id, SupplierPayment.tenant_id == app.tenant_id)
    ).scalar_one()
    out.paid_amount = q2(Decimal(payments_total))
    return out


def list_applications(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams, *, status_filter: str | None = None, counterparty_id: uuid.UUID | None = None) -> tuple[list[ApplicationOut], int]:
    stmt = select(PaymentApplication).where(PaymentApplication.tenant_id == tenant_id, PaymentApplication.project_id == project_id)
    if status_filter:
        stmt = stmt.where(PaymentApplication.status == status_filter)
    if counterparty_id:
        stmt = stmt.where(PaymentApplication.counterparty_id == counterparty_id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(PaymentApplication.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [_application_out(session, r) for r in rows], int(total)


def get_application(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, app_id: uuid.UUID) -> ApplicationOut:
    row = session.execute(select(PaymentApplication).where(PaymentApplication.id == app_id, PaymentApplication.tenant_id == tenant_id, PaymentApplication.project_id == project_id)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Payment application not found")
    return _application_out(session, row)


def _validate_application_lines(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID,
    counterparty_id: uuid.UUID, currency: str, lines: list[tuple[uuid.UUID, Decimal]],
    *, exclude_application_id: uuid.UUID | None = None, enforce_occupancy: bool = True,
) -> dict[uuid.UUID, Decimal]:
    from app.modules.v010_common import ensure_partner
    ensure_partner(session, tenant_id, counterparty_id, ())
    totals: dict[uuid.UUID, Decimal] = {}
    for payable_item_id, amount in lines:
        amount = q2(amount)
        if amount <= 0:
            raise ValidationError("Applied amount must be positive", code="non_positive_amount")
        totals[payable_item_id] = q2(totals.get(payable_item_id, ZERO) + amount)
    for payable_item_id, amount in totals.items():
        item = session.execute(
            select(PayableItem)
            .join(AccountPayable, AccountPayable.id == PayableItem.payable_id)
            .where(
                PayableItem.id == payable_item_id,
                PayableItem.tenant_id == tenant_id,
                PayableItem.project_id == project_id,
            )
        ).scalar_one_or_none()
        if item is None:
            raise NotFoundError("Payable item not found")
        payable = session.execute(select(AccountPayable).where(AccountPayable.id == item.payable_id)).scalar_one()
        if payable.status == "cancelled" or item.status == "cancelled":
            raise ConflictError("Payable item is cancelled", code="payable_cancelled")
        if payable.counterparty_id != counterparty_id:
            raise ValidationError("Payable item belongs to a different counterparty", code="counterparty_mismatch")
        if payable.currency != currency:
            raise ValidationError("Payable item currency mismatch", code="currency_mismatch")
        if enforce_occupancy:
            occ = _application_occupancy(session, tenant_id, payable_item_id, exclude_application_id)
            available = q2(item.amount - item.paid_amount - occ)
            if amount > available:
                raise ConflictError(
                    "Applied amount exceeds payable available amount",
                    code="over_application",
                    details={"available": str(available), "requested": str(amount)},
                )
    return totals


def create_application(
    session: Session, principal: Principal, project_id: uuid.UUID, payload: ApplicationCreate,
    *, idempotency_key: str | None = None,
) -> ApplicationOut:
    fp_payload = payload.model_dump(mode="json")
    existing = check_idempotency(session, PaymentApplication, tenant_id=principal.tenant_id, idempotency_key=idempotency_key, request_payload=fp_payload, resource_label="payment application")
    if existing is not None:
        return _application_out(session, existing)
    lines = [(i.payable_item_id, i.applied_amount) for i in payload.items]
    totals = _validate_application_lines(session, principal.tenant_id, project_id, payload.counterparty_id, payload.currency, lines)
    total = q2(sum(totals.values(), ZERO))
    app = PaymentApplication(
        tenant_id=principal.tenant_id, project_id=project_id,
        application_no=f"PA-{uuid.uuid4().hex[:12].upper()}",
        counterparty_id=payload.counterparty_id, currency=payload.currency,
        status="draft", total_applied_amount=total,
        idempotency_key=idempotency_key,
        request_fingerprint=fingerprint(fp_payload) if idempotency_key else None,
        created_by=principal.user_id,
    )
    session.add(app)
    session.flush()
    for idx, line in enumerate(payload.items, start=1):
        session.add(PaymentApplicationItem(
            tenant_id=principal.tenant_id, project_id=project_id,
            application_id=app.id, line_no=idx,
            payable_item_id=line.payable_item_id, applied_amount=q2(line.applied_amount),
        ))
    session.flush()
    audit(session, principal, "payable.updated", "payment_application", app.id, {"application_no": app.application_no, "total_applied_amount": str(total), "action": "created"})
    out = _application_out(session, app)
    session.commit()
    return out


def submit_application(session: Session, principal: Principal, project_id: uuid.UUID, app_id: uuid.UUID) -> ApplicationOut:
    app = session.execute(
        select(PaymentApplication).where(PaymentApplication.id == app_id, PaymentApplication.tenant_id == principal.tenant_id, PaymentApplication.project_id == project_id).with_for_update()
    ).scalar_one_or_none()
    if app is None:
        raise NotFoundError("Payment application not found")
    if app.status != "draft":
        raise ConflictError("Only draft applications can be submitted", code="invalid_status")
    items = session.execute(select(PaymentApplicationItem).where(PaymentApplicationItem.application_id == app.id).order_by(PaymentApplicationItem.line_no)).scalars().all()
    if not items:
        raise ValidationError("Application has no items", code="empty_application")
    # lock payable items in deterministic order
    item_ids = sorted({i.payable_item_id for i in items}, key=str)
    locked = {
        row.id: row
        for row in session.execute(
            select(PayableItem).where(PayableItem.tenant_id == principal.tenant_id, PayableItem.id.in_(item_ids)).order_by(PayableItem.id).with_for_update()
        ).scalars()
    }
    totals: dict[uuid.UUID, Decimal] = {}
    for i in items:
        totals[i.payable_item_id] = q2(totals.get(i.payable_item_id, ZERO) + i.applied_amount)
    for payable_item_id, amount in totals.items():
        item = locked.get(payable_item_id)
        if item is None:
            raise NotFoundError("Payable item not found")
        payable = session.execute(select(AccountPayable).where(AccountPayable.id == item.payable_id)).scalar_one()
        if payable.status == "cancelled" or item.status == "cancelled":
            raise ConflictError("Payable item is cancelled", code="payable_cancelled")
        occ = _application_occupancy(session, principal.tenant_id, payable_item_id, app.id)
        available = q2(item.amount - item.paid_amount - occ)
        if amount > available:
            raise ConflictError("Applied amount exceeds payable available amount", code="over_application", details={"available": str(available), "requested": str(amount)})
    app.status = "submitted"
    app.submitted_by = principal.user_id
    app.submitted_at = _now()
    audit(session, principal, "payable.submitted", "payment_application", app.id, {"application_no": app.application_no, "total_applied_amount": str(app.total_applied_amount)})
    session.flush()
    out = _application_out(session, app)
    session.commit()
    return out


def review_application(session: Session, principal: Principal, project_id: uuid.UUID, app_id: uuid.UUID, payload: ReviewRequest) -> ApplicationOut:
    app = session.execute(
        select(PaymentApplication).where(PaymentApplication.id == app_id, PaymentApplication.tenant_id == principal.tenant_id, PaymentApplication.project_id == project_id).with_for_update()
    ).scalar_one_or_none()
    if app is None:
        raise NotFoundError("Payment application not found")
    if app.status != "submitted":
        raise ConflictError("Only submitted applications can be reviewed", code="invalid_status")
    forbid_self_review(app.submitted_by, principal.user_id)
    app.reviewed_by = principal.user_id
    app.reviewed_at = _now()
    app.review_comment = payload.comment
    items = session.execute(select(PaymentApplicationItem).where(PaymentApplicationItem.application_id == app.id)).scalars().all()
    if payload.approve:
        app.status = "approved"
        total_approved = ZERO
        for i in items:
            i.approved_amount = i.applied_amount
            total_approved = q2(total_approved + i.applied_amount)
        app.total_approved_amount = total_approved
        audit(session, principal, "payable.approved", "payment_application", app.id, {"application_no": app.application_no, "total_approved_amount": str(total_approved)}, reason=payload.comment)
    else:
        app.status = "rejected"
        audit(session, principal, "payable.rejected", "payment_application", app.id, {"application_no": app.application_no}, reason=payload.comment)
    session.flush()
    out = _application_out(session, app)
    session.commit()
    return out


def cancel_application(session: Session, principal: Principal, project_id: uuid.UUID, app_id: uuid.UUID) -> ApplicationOut:
    app = session.execute(
        select(PaymentApplication).where(PaymentApplication.id == app_id, PaymentApplication.tenant_id == principal.tenant_id, PaymentApplication.project_id == project_id).with_for_update()
    ).scalar_one_or_none()
    if app is None:
        raise NotFoundError("Payment application not found")
    if app.status not in ("draft", "submitted"):
        raise ConflictError("Only draft/submitted applications can be cancelled", code="invalid_status")
    app.status = "cancelled"
    audit(session, principal, "payable.updated", "payment_application", app.id, {"application_no": app.application_no, "action": "cancelled"})
    session.flush()
    out = _application_out(session, app)
    session.commit()
    return out


# --- payments --------------------------------------------------------------


def _payment_out(session: Session, payment: SupplierPayment) -> PaymentOut:
    items = session.execute(select(SupplierPaymentItem).where(SupplierPaymentItem.payment_id == payment.id)).scalars().all()
    out = PaymentOut.model_validate(payment)
    out.items = [PaymentItemOut.model_validate(i) for i in items]
    return out


def list_payments(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams) -> tuple[list[PaymentOut], int]:
    stmt = select(SupplierPayment).where(SupplierPayment.tenant_id == tenant_id, SupplierPayment.project_id == project_id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(SupplierPayment.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [_payment_out(session, r) for r in rows], int(total)


def get_payment(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, payment_id: uuid.UUID) -> PaymentOut:
    row = session.execute(select(SupplierPayment).where(SupplierPayment.id == payment_id, SupplierPayment.tenant_id == tenant_id, SupplierPayment.project_id == project_id)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Supplier payment not found")
    return _payment_out(session, row)


def _refresh_payable_status(session: Session, payable: AccountPayable) -> None:
    items = session.execute(select(PayableItem).where(PayableItem.payable_id == payable.id)).scalars().all()
    total = q2(sum((i.amount for i in items), ZERO))
    paid = q2(sum((i.paid_amount for i in items), ZERO))
    payable.paid_amount = paid
    if paid >= total:
        payable.status = "paid"
        for i in items:
            if i.status != "cancelled":
                i.status = "paid"
    elif paid > 0:
        payable.status = "partially_paid"
        for i in items:
            if i.status == "open" and i.paid_amount > 0:
                i.status = "partially_paid"
            if i.status != "cancelled" and i.paid_amount >= i.amount:
                i.status = "paid"
    else:
        if payable.status != "cancelled":
            payable.status = "open"
            for i in items:
                if i.status != "cancelled":
                    i.status = "open"
    session.flush()


def register_payment(
    session: Session, principal: Principal, project_id: uuid.UUID, payload: PaymentCreate,
    *, idempotency_key: str | None = None,
) -> PaymentOut:
    fp_payload = payload.model_dump(mode="json")
    existing = check_idempotency(session, SupplierPayment, tenant_id=principal.tenant_id, idempotency_key=idempotency_key, request_payload=fp_payload, resource_label="supplier payment")
    if existing is not None:
        return _payment_out(session, existing)
    # Resolve application unlocked to collect payable item ids, then lock in canonical order.
    app_ref = session.execute(
        select(PaymentApplication).where(
            PaymentApplication.id == payload.application_id,
            PaymentApplication.tenant_id == principal.tenant_id,
            PaymentApplication.project_id == project_id,
        )
    ).scalar_one_or_none()
    if app_ref is None:
        raise NotFoundError("Payment application not found")
    items_req = sorted(payload.items, key=lambda i: str(i.payable_item_id))
    for i in items_req:
        if q2(i.amount) <= 0:
            raise ValidationError("Payment amount must be positive", code="non_positive_amount")
    # lock payable headers (via item ids) -> payable items -> application -> payment rows
    item_ids = [i.payable_item_id for i in items_req]
    item_refs = session.execute(
        select(PayableItem).where(PayableItem.tenant_id == principal.tenant_id, PayableItem.id.in_(item_ids))
    ).scalars().all()
    if len({i.id for i in item_refs}) != len(set(item_ids)):
        raise NotFoundError("Payable item not found")
    payable_ids = sorted({i.payable_id for i in item_refs}, key=str)
    payables = {
        p.id: p
        for p in session.execute(
            select(AccountPayable).where(AccountPayable.tenant_id == principal.tenant_id, AccountPayable.id.in_(payable_ids)).order_by(AccountPayable.id).with_for_update()
        ).scalars()
    }
    payable_items = {
        i.id: i
        for i in session.execute(
            select(PayableItem).where(PayableItem.tenant_id == principal.tenant_id, PayableItem.id.in_(item_ids)).order_by(PayableItem.id).with_for_update()
        ).scalars()
    }
    app = session.execute(
        select(PaymentApplication).where(PaymentApplication.id == payload.application_id, PaymentApplication.tenant_id == principal.tenant_id).with_for_update()
    ).scalar_one()
    if app.status != "approved":
        raise ConflictError("Payment application must be approved before payment", code="application_not_approved")
    app_items = session.execute(select(PaymentApplicationItem).where(PaymentApplicationItem.application_id == app.id)).scalars().all()
    app_item_by_payable_item = {i.payable_item_id: i for i in app_items}
    already_paid_total = Decimal(
        session.execute(
            select(func.coalesce(func.sum(SupplierPaymentItem.amount - SupplierPaymentItem.reversed_amount), 0))
            .join(SupplierPayment, SupplierPayment.id == SupplierPaymentItem.payment_id)
            .where(SupplierPayment.application_id == app.id, SupplierPayment.tenant_id == principal.tenant_id)
        ).scalar_one()
    )
    check_app_paid = already_paid_total
    for req in items_req:
        ai = app_item_by_payable_item.get(req.payable_item_id)
        if ai is None:
            raise ValidationError("Payable item does not belong to the application", code="application_item_mismatch")
        item = payable_items[req.payable_item_id]
        payable = payables[item.payable_id]
        if payable.status == "cancelled" or item.status == "cancelled":
            raise ConflictError("Payable item is cancelled", code="payable_cancelled")
        if payable.counterparty_id != app.counterparty_id or payable.currency != app.currency:
            raise ValidationError("Payable mismatch with application", code="application_payable_mismatch")
        approved_line = q2(ai.approved_amount or ai.applied_amount)
        paid_line_on_this_app = Decimal(
            session.execute(
                select(func.coalesce(func.sum(SupplierPaymentItem.amount - SupplierPaymentItem.reversed_amount), 0))
                .join(SupplierPayment, SupplierPayment.id == SupplierPaymentItem.payment_id)
                .where(
                    SupplierPayment.application_id == app.id,
                    SupplierPayment.tenant_id == principal.tenant_id,
                    SupplierPaymentItem.payable_item_id == item.id,
                )
            ).scalar_one()
        )
        if q2(req.amount) > q2(approved_line - paid_line_on_this_app):
            raise ConflictError("Payment exceeds approved unpaid amount", code="over_payment", details={"available": str(q2(approved_line - paid_line_on_this_app))})
        if q2(req.amount) > q2(item.amount - item.paid_amount):
            raise ConflictError("Payment exceeds payable unpaid amount", code="over_payment")
        check_app_paid = q2(check_app_paid + req.amount)
    if app.total_approved_amount is not None and check_app_paid > app.total_approved_amount:
        raise ConflictError("Payment exceeds application approved total", code="over_payment")
    payment = SupplierPayment(
        tenant_id=principal.tenant_id, project_id=project_id,
        payment_no=f"SP-{uuid.uuid4().hex[:12].upper()}",
        application_id=app.id, amount=q2(sum((q2(i.amount) for i in items_req), ZERO)),
        paid_at=payload.paid_at, payment_method=payload.payment_method,
        reference_no=payload.reference_no, voucher_document_id=payload.voucher_document_id,
        reversed_amount=ZERO, status="posted", idempotency_key=idempotency_key,
        request_fingerprint=fingerprint(fp_payload) if idempotency_key else None,
        recorded_by=principal.user_id,
    )
    session.add(payment)
    session.flush()
    for req in items_req:
        item = payable_items[req.payable_item_id]
        item.paid_amount = q2(item.paid_amount + q2(req.amount))
        session.add(SupplierPaymentItem(
            tenant_id=principal.tenant_id, project_id=project_id, payment_id=payment.id,
            payable_item_id=item.id, amount=q2(req.amount), reversed_amount=ZERO,
        ))
    for p in payables.values():
        _refresh_payable_status(session, p)
    audit(session, principal, "payment.paid", "supplier_payment", payment.id, {"payment_no": payment.payment_no, "amount": str(payment.amount), "application_id": str(app.id), "paid_at": str(payload.paid_at)})
    out = _payment_out(session, payment)
    session.commit()
    return out


def create_reversal(
    session: Session, principal: Principal, project_id: uuid.UUID, payload: ReversalCreate,
    *, idempotency_key: str | None = None,
) -> ReversalOut:
    fp_payload = payload.model_dump(mode="json")
    existing = check_idempotency(session, PaymentReversal, tenant_id=principal.tenant_id, idempotency_key=idempotency_key, request_payload=fp_payload, resource_label="payment reversal")
    if existing is not None:
        return ReversalOut.model_validate(existing)
    ref = session.execute(
        select(SupplierPayment).where(SupplierPayment.id == payload.payment_id, SupplierPayment.tenant_id == principal.tenant_id, SupplierPayment.project_id == project_id)
    ).scalar_one_or_none()
    if ref is None:
        raise NotFoundError("Supplier payment not found")
    payment_items_ref = session.execute(select(SupplierPaymentItem).where(SupplierPaymentItem.payment_id == ref.id)).scalars().all()
    payable_item_ids = sorted([i.payable_item_id for i in payment_items_ref], key=str)
    payable_item_refs = session.execute(select(PayableItem).where(PayableItem.tenant_id == principal.tenant_id, PayableItem.id.in_(payable_item_ids))).scalars().all()
    payable_ids = sorted({i.payable_id for i in payable_item_refs}, key=str)
    payables = {
        p.id: p for p in session.execute(
            select(AccountPayable).where(AccountPayable.tenant_id == principal.tenant_id, AccountPayable.id.in_(payable_ids)).order_by(AccountPayable.id).with_for_update()
        ).scalars()
    }
    payable_items = {
        i.id: i for i in session.execute(
            select(PayableItem).where(PayableItem.tenant_id == principal.tenant_id, PayableItem.id.in_(payable_item_ids)).order_by(PayableItem.id).with_for_update()
        ).scalars()
    }
    session.execute(select(PaymentApplication).where(PaymentApplication.id == ref.application_id).with_for_update()).scalar_one()
    payment = session.execute(select(SupplierPayment).where(SupplierPayment.id == ref.id).with_for_update()).scalar_one()
    payment_items = session.execute(select(SupplierPaymentItem).where(SupplierPaymentItem.payment_id == payment.id).order_by(SupplierPaymentItem.id).with_for_update()).scalars().all()
    amount = q2(payload.amount)
    if amount <= 0 or amount > q2(payment.amount - payment.reversed_amount):
        raise ConflictError("Reversal amount exceeds reversable amount", code="over_reversal")
    reversal = PaymentReversal(
        tenant_id=principal.tenant_id, project_id=project_id,
        reversal_no=f"PR-{uuid.uuid4().hex[:12].upper()}", payment_id=payment.id,
        amount=amount, reason=payload.reason, reversed_at=payload.reversed_at,
        idempotency_key=idempotency_key,
        request_fingerprint=fingerprint(fp_payload) if idempotency_key else None,
        reversed_by=principal.user_id,
    )
    session.add(reversal)
    session.flush()
    remaining = amount
    for pi in payment_items:
        if remaining <= 0:
            break
        avail = q2(pi.amount - pi.reversed_amount)
        if avail <= 0:
            continue
        take = min(avail, remaining)
        pi.reversed_amount = q2(pi.reversed_amount + take)
        item = payable_items[pi.payable_item_id]
        item.paid_amount = q2(item.paid_amount - take)
        session.add(PaymentReversalItem(
            tenant_id=principal.tenant_id, project_id=project_id, reversal_id=reversal.id,
            payment_item_id=pi.id, payable_item_id=item.id, amount=take,
        ))
        remaining = q2(remaining - take)
    if remaining != 0:
        raise ConflictError("Unable to allocate reversal amount", code="reversal_allocation_failed")
    payment.reversed_amount = q2(payment.reversed_amount + amount)
    for p in payables.values():
        _refresh_payable_status(session, p)
    audit(session, principal, "payment.reversed", "payment_reversal", reversal.id, {"reversal_no": reversal.reversal_no, "payment_id": str(payment.id), "amount": str(amount)}, reason=payload.reason)
    out = ReversalOut.model_validate(reversal)
    session.commit()
    return out


def list_reversals(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams) -> tuple[list[ReversalOut], int]:
    stmt = select(PaymentReversal).where(PaymentReversal.tenant_id == tenant_id, PaymentReversal.project_id == project_id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(PaymentReversal.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [ReversalOut.model_validate(r) for r in rows], int(total)


# --- summary / aging -------------------------------------------------------


def summary(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> PayableSummaryOut:
    payables = session.execute(select(AccountPayable).where(AccountPayable.tenant_id == tenant_id, AccountPayable.project_id == project_id, AccountPayable.status != "cancelled")).scalars().all()
    total = q2(Decimal(session.execute(
        select(func.coalesce(func.sum(PayableItem.amount), 0))
        .join(AccountPayable, AccountPayable.id == PayableItem.payable_id)
        .where(AccountPayable.tenant_id == tenant_id, AccountPayable.project_id == project_id, AccountPayable.status != "cancelled", PayableItem.status != "cancelled")
    ).scalar_one()))
    paid = q2(Decimal(session.execute(
        select(func.coalesce(func.sum(SupplierPayment.amount - SupplierPayment.reversed_amount), 0))
        .where(SupplierPayment.tenant_id == tenant_id, SupplierPayment.project_id == project_id)
    ).scalar_one()))
    unpaid = q2(total - paid)
    instances = [p.id for p in payables]
    applied = ZERO
    approved_unpaid = ZERO
    if instances:
        applied = q2(Decimal(session.execute(
            select(func.coalesce(func.sum(PayableItem.amount - PayableItem.paid_amount), 0))
            .join(AccountPayable, AccountPayable.id == PayableItem.payable_id)
            .where(AccountPayable.tenant_id == tenant_id, AccountPayable.project_id == project_id, AccountPayable.status != "cancelled", PayableItem.status != "cancelled")
        ).scalar_one()))
        approved = q2(Decimal(session.execute(
            select(func.coalesce(func.sum(PaymentApplicationItem.approved_amount), 0))
            .join(PaymentApplication, PaymentApplication.id == PaymentApplicationItem.application_id)
            .where(PaymentApplication.tenant_id == tenant_id, PaymentApplication.project_id == project_id, PaymentApplication.status == "approved")
        ).scalar_one()))
        approved_unpaid = q2(max(approved - paid, ZERO))
    return PayableSummaryOut(
        project_id=project_id, total_payable=total, paid_amount=paid,
        unpaid_amount=unpaid, applied_amount=applied, approved_unpaid_amount=approved_unpaid,
    )


def aging(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, *, as_of: date | None = None) -> AgingOut:
    today = as_of or date.today()
    items = session.execute(
        select(PayableItem)
        .join(AccountPayable, AccountPayable.id == PayableItem.payable_id)
        .where(AccountPayable.tenant_id == tenant_id, AccountPayable.project_id == project_id, AccountPayable.status != "cancelled", PayableItem.status != "cancelled")
    ).scalars().all()
    buckets = {"未到期": ZERO, "逾期1-30天": ZERO, "逾期31-60天": ZERO, "逾期61-90天": ZERO, "逾期90天以上": ZERO}
    for item in items:
        unpaid = q2(item.amount - item.paid_amount)
        if unpaid <= 0:
            continue
        days = (today - item.due_date).days
        if days <= 0:
            buckets["未到期"] += unpaid
        elif days <= 30:
            buckets["逾期1-30天"] += unpaid
        elif days <= 60:
            buckets["逾期31-60天"] += unpaid
        elif days <= 90:
            buckets["逾期61-90天"] += unpaid
        else:
            buckets["逾期90天以上"] += unpaid
    total = q2(sum(buckets.values(), ZERO))
    return AgingOut(project_id=project_id, buckets=[AgingBucket(label=k, amount=v) for k, v in buckets.items()], total_unpaid=total)
