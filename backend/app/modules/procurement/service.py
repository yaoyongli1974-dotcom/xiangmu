"""Procurement request, order, change, receipt and return services."""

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
from app.modules.cost import ledger
from app.modules.materials import service as materials_service
from app.modules.payables import service as payables_service
from app.modules.procurement.models import (
    PurchaseOrder,
    PurchaseOrderChange,
    PurchaseOrderItem,
    PurchaseReceipt,
    PurchaseReceiptItem,
    PurchaseRequest,
    PurchaseRequestItem,
    PurchaseReturn,
)
from app.modules.procurement.schemas import (
    OrderChangeCreate,
    OrderChangeOut,
    OrderCreate,
    OrderItemOut,
    OrderOut,
    OrderUpdate,
    ReceiptCreate,
    ReceiptItemOut,
    ReceiptOut,
    RequestCreate,
    RequestItemOut,
    RequestOut,
    ReturnCreate,
    ReturnOut,
    ReviewRequest,
)
from app.modules.v010_common import (
    ZERO,
    audit,
    category_by_code,
    check_idempotency,
    ensure_partner,
    fingerprint,
    forbid_self_review,
    q2,
    q4,
)


def _now() -> datetime:
    return datetime.now(UTC)


def _item_amount(quantity: Decimal, unit_price: Decimal) -> Decimal:
    return q2(q4(quantity) * q4(unit_price))


# --- requests --------------------------------------------------------------


def _request_out(session: Session, req: PurchaseRequest) -> RequestOut:
    items = session.execute(select(PurchaseRequestItem).where(PurchaseRequestItem.request_id == req.id).order_by(PurchaseRequestItem.line_no)).scalars().all()
    out = RequestOut.model_validate(req)
    out.items = [RequestItemOut.model_validate(i) for i in items]
    return out


def create_request(session: Session, principal: Principal, project_id: uuid.UUID, payload: RequestCreate) -> RequestOut:
    no = payload.request_no or f"PR-{uuid.uuid4().hex[:12].upper()}"
    exists = session.execute(select(PurchaseRequest.id).where(PurchaseRequest.tenant_id == principal.tenant_id, PurchaseRequest.project_id == project_id, PurchaseRequest.request_no == no)).scalar_one_or_none()
    if exists:
        raise ConflictError("Purchase request number exists", code="request_no_exists")
    req = PurchaseRequest(tenant_id=principal.tenant_id, project_id=project_id, request_no=no, status="draft", needed_date=payload.needed_date, reason=payload.reason, created_by=principal.user_id)
    session.add(req)
    session.flush()
    for idx, item in enumerate(payload.items, start=1):
        if item.quantity <= 0:
            raise ValidationError("Quantity must be positive", code="non_positive_quantity")
        session.add(PurchaseRequestItem(
            tenant_id=principal.tenant_id, project_id=project_id, request_id=req.id, line_no=idx,
            material_id=item.material_id, description=item.description, unit=item.unit,
            quantity=q4(item.quantity), estimated_unit_price=q4(item.estimated_unit_price),
            estimated_amount=_item_amount(item.quantity, item.estimated_unit_price),
            wbs_node_id=item.wbs_node_id, quantity_item_id=item.quantity_item_id, task_id=item.task_id,
        ))
    session.flush()
    audit(session, principal, "procurement.requested", "purchase_request", req.id, {"request_no": no, "action": "created"})
    out = _request_out(session, req)
    session.commit()
    return out


def list_requests(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams, *, status_filter: str | None = None) -> tuple[list[RequestOut], int]:
    stmt = select(PurchaseRequest).where(PurchaseRequest.tenant_id == tenant_id, PurchaseRequest.project_id == project_id)
    if status_filter:
        stmt = stmt.where(PurchaseRequest.status == status_filter)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(PurchaseRequest.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [_request_out(session, r) for r in rows], int(total)


def get_request(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, request_id: uuid.UUID) -> RequestOut:
    req = session.execute(select(PurchaseRequest).where(PurchaseRequest.id == request_id, PurchaseRequest.tenant_id == tenant_id, PurchaseRequest.project_id == project_id)).scalar_one_or_none()
    if req is None:
        raise NotFoundError("Purchase request not found")
    return _request_out(session, req)


def submit_request(session: Session, principal: Principal, project_id: uuid.UUID, request_id: uuid.UUID) -> RequestOut:
    req = session.execute(select(PurchaseRequest).where(PurchaseRequest.id == request_id, PurchaseRequest.tenant_id == principal.tenant_id, PurchaseRequest.project_id == project_id).with_for_update()).scalar_one_or_none()
    if req is None:
        raise NotFoundError("Purchase request not found")
    if req.status != "draft":
        raise ConflictError("Only draft requests can be submitted", code="invalid_status")
    req.status = "submitted"
    req.submitted_by = principal.user_id
    req.submitted_at = _now()
    audit(session, principal, "procurement.requested", "purchase_request", req.id, {"request_no": req.request_no, "action": "submitted"})
    session.flush()
    out = _request_out(session, req)
    session.commit()
    return out


def review_request(session: Session, principal: Principal, project_id: uuid.UUID, request_id: uuid.UUID, payload: ReviewRequest) -> RequestOut:
    req = session.execute(select(PurchaseRequest).where(PurchaseRequest.id == request_id, PurchaseRequest.tenant_id == principal.tenant_id, PurchaseRequest.project_id == project_id).with_for_update()).scalar_one_or_none()
    if req is None:
        raise NotFoundError("Purchase request not found")
    if req.status != "submitted":
        raise ConflictError("Only submitted requests can be reviewed", code="invalid_status")
    forbid_self_review(req.submitted_by, principal.user_id)
    req.status = "approved" if payload.approve else "rejected"
    req.reviewed_by = principal.user_id
    req.reviewed_at = _now()
    req.review_comment = payload.comment
    audit(session, principal, "procurement.approved" if payload.approve else "procurement.rejected", "purchase_request", req.id, {"request_no": req.request_no}, reason=payload.comment)
    session.flush()
    out = _request_out(session, req)
    session.commit()
    return out


def cancel_request(session: Session, principal: Principal, project_id: uuid.UUID, request_id: uuid.UUID) -> RequestOut:
    req = session.execute(select(PurchaseRequest).where(PurchaseRequest.id == request_id, PurchaseRequest.tenant_id == principal.tenant_id, PurchaseRequest.project_id == project_id).with_for_update()).scalar_one_or_none()
    if req is None:
        raise NotFoundError("Purchase request not found")
    if req.status not in ("draft", "submitted"):
        raise ConflictError("Only draft/submitted requests can be cancelled", code="invalid_status")
    req.status = "cancelled"
    audit(session, principal, "procurement.cancelled", "purchase_request", req.id, {"request_no": req.request_no})
    session.flush()
    out = _request_out(session, req)
    session.commit()
    return out


# --- orders ----------------------------------------------------------------


def _order_out(session: Session, order: PurchaseOrder) -> OrderOut:
    items = session.execute(select(PurchaseOrderItem).where(PurchaseOrderItem.order_id == order.id).order_by(PurchaseOrderItem.line_no)).scalars().all()
    out = OrderOut.model_validate(order)
    out_items: list[OrderItemOut] = []
    for i in items:
        oi = OrderItemOut.model_validate(i)
        oi.remaining_quantity = q4(i.quantity - i.received_quantity - i.cancelled_quantity)
        out_items.append(oi)
    out.items = out_items
    return out


def _build_order_items(principal: Principal, project_id: uuid.UUID, items_in: list[Any]) -> tuple[Decimal, list[PurchaseOrderItem]]:
    total = ZERO
    items: list[PurchaseOrderItem] = []
    for idx, item in enumerate(items_in, start=1):
        if item.quantity <= 0 or item.unit_price < 0:
            raise ValidationError("Quantity must be positive and price non-negative", code="invalid_values")
        amount = _item_amount(item.quantity, item.unit_price)
        total += amount
        items.append(PurchaseOrderItem(
            tenant_id=principal.tenant_id, project_id=project_id, line_no=idx,
            material_id=item.material_id, item_name=item.item_name, spec=item.spec,
            unit=item.unit, quantity=q4(item.quantity), unit_price=q4(item.unit_price),
            amount=amount, wbs_node_id=item.wbs_node_id, quantity_item_id=item.quantity_item_id,
            task_id=item.task_id, received_quantity=ZERO, cancelled_quantity=ZERO,
        ))
    return q2(total), items


def create_order(session: Session, principal: Principal, project_id: uuid.UUID, payload: OrderCreate) -> OrderOut:
    ensure_partner(session, principal.tenant_id, payload.supplier_partner_id, ("supplier",))
    partner = session.execute(select(__import__("app.modules.partners.models", fromlist=["BusinessPartner"]).BusinessPartner).where(__import__("app.modules.partners.models", fromlist=["BusinessPartner"]).BusinessPartner.id == payload.supplier_partner_id)).scalar_one()
    if partner.partner_category != "supplier":
        raise ValidationError("Partner must be a supplier", code="partner_category_mismatch")
    if payload.purchase_request_id is not None:
        req = session.execute(select(PurchaseRequest).where(PurchaseRequest.id == payload.purchase_request_id, PurchaseRequest.tenant_id == principal.tenant_id, PurchaseRequest.project_id == project_id)).scalar_one_or_none()
        if req is None:
            raise NotFoundError("Purchase request not found")
        if req.status != "approved":
            raise ConflictError("Purchase request must be approved", code="request_not_approved")
    no = payload.order_no or f"PO-{uuid.uuid4().hex[:12].upper()}"
    if session.execute(select(PurchaseOrder.id).where(PurchaseOrder.tenant_id == principal.tenant_id, PurchaseOrder.project_id == project_id, PurchaseOrder.order_no == no)).scalar_one_or_none():
        raise ConflictError("Order number exists", code="order_no_exists")
    total, items = _build_order_items(principal, project_id, payload.items)
    order = PurchaseOrder(
        tenant_id=principal.tenant_id, project_id=project_id, order_no=no,
        supplier_partner_id=payload.supplier_partner_id, purchase_request_id=payload.purchase_request_id,
        contract_no=payload.contract_no, contract_name=payload.contract_name,
        currency=payload.currency, tax_included=payload.tax_included, order_amount=total,
        status="draft", order_date=payload.order_date or date.today(),
        expected_delivery_date=payload.expected_delivery_date, payment_terms=payload.payment_terms,
        created_by=principal.user_id,
    )
    session.add(order)
    session.flush()
    for item in items:
        item.order_id = order.id
        session.add(item)
    session.flush()
    audit(session, principal, "procurement.updated", "purchase_order", order.id, {"order_no": no, "action": "created", "order_amount": str(total)})
    out = _order_out(session, order)
    session.commit()
    return out


def list_orders(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams, *, status_filter: str | None = None, supplier_partner_id: uuid.UUID | None = None, keyword: str | None = None) -> tuple[list[OrderOut], int]:
    stmt = select(PurchaseOrder).where(PurchaseOrder.tenant_id == tenant_id, PurchaseOrder.project_id == project_id)
    if status_filter:
        stmt = stmt.where(PurchaseOrder.status == status_filter)
    if supplier_partner_id:
        stmt = stmt.where(PurchaseOrder.supplier_partner_id == supplier_partner_id)
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(or_(PurchaseOrder.order_no.ilike(like), PurchaseOrder.contract_name.ilike(like)))
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(PurchaseOrder.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [_order_out(session, r) for r in rows], int(total)


def get_order(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, order_id: uuid.UUID) -> OrderOut:
    order = session.execute(select(PurchaseOrder).where(PurchaseOrder.id == order_id, PurchaseOrder.tenant_id == tenant_id, PurchaseOrder.project_id == project_id)).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Purchase order not found")
    return _order_out(session, order)


def update_order(session: Session, principal: Principal, project_id: uuid.UUID, order_id: uuid.UUID, payload: OrderUpdate) -> OrderOut:
    order = session.execute(select(PurchaseOrder).where(PurchaseOrder.id == order_id, PurchaseOrder.tenant_id == principal.tenant_id, PurchaseOrder.project_id == project_id).with_for_update()).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Purchase order not found")
    if order.status != "draft":
        raise ConflictError("Only draft orders can be edited", code="invalid_status")
    data = payload.model_dump(exclude_unset=True)
    for f in ("contract_no", "contract_name", "expected_delivery_date", "payment_terms"):
        if f in data:
            setattr(order, f, data[f])
    if payload.items is not None:
        for old in session.execute(select(PurchaseOrderItem).where(PurchaseOrderItem.order_id == order.id)).scalars():
            session.delete(old)
        session.flush()
        total, items = _build_order_items(principal, project_id, payload.items)
        for item in items:
            item.order_id = order.id
            session.add(item)
        order.order_amount = total
    session.flush()
    audit(session, principal, "procurement.updated", "purchase_order", order.id, {"order_no": order.order_no, "action": "updated"})
    out = _order_out(session, order)
    session.commit()
    return out


def submit_order(session: Session, principal: Principal, project_id: uuid.UUID, order_id: uuid.UUID) -> OrderOut:
    order = session.execute(select(PurchaseOrder).where(PurchaseOrder.id == order_id, PurchaseOrder.tenant_id == principal.tenant_id, PurchaseOrder.project_id == project_id).with_for_update()).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Purchase order not found")
    if order.status != "draft":
        raise ConflictError("Only draft orders can be submitted", code="invalid_status")
    order.status = "submitted"
    order.submitted_by = principal.user_id
    order.submitted_at = _now()
    audit(session, principal, "procurement.ordered", "purchase_order", order.id, {"order_no": order.order_no, "action": "submitted", "order_amount": str(order.order_amount)})
    session.flush()
    out = _order_out(session, order)
    session.commit()
    return out


def review_order(session: Session, principal: Principal, project_id: uuid.UUID, order_id: uuid.UUID, payload: ReviewRequest) -> OrderOut:
    order = session.execute(select(PurchaseOrder).where(PurchaseOrder.id == order_id, PurchaseOrder.tenant_id == principal.tenant_id, PurchaseOrder.project_id == project_id).with_for_update()).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Purchase order not found")
    if order.status != "submitted":
        raise ConflictError("Only submitted orders can be reviewed", code="invalid_status")
    forbid_self_review(order.submitted_by, principal.user_id)
    order.reviewed_by = principal.user_id
    order.reviewed_at = _now()
    order.review_comment = payload.comment
    items = session.execute(select(PurchaseOrderItem).where(PurchaseOrderItem.order_id == order.id).order_by(PurchaseOrderItem.line_no)).scalars().all()
    if payload.approve:
        order.status = "approved"
        category = category_by_code(session, principal.tenant_id, "MATERIAL")
        for item in items:
            ledger.post_commitment(
                session, tenant_id=principal.tenant_id, project_id=project_id,
                source_domain="purchase_order", source_id=order.id, source_line_id=item.id,
                source_version=order.change_version, cost_category_id=category.id,
                wbs_node_id=item.wbs_node_id, amount=item.amount, currency=order.currency,
                actor_id=principal.user_id, fulfilled_basis="receipt",
            )
        audit(session, principal, "procurement.approved", "purchase_order", order.id, {"order_no": order.order_no, "order_amount": str(order.order_amount)}, reason=payload.comment)
    else:
        order.status = "rejected"
        audit(session, principal, "procurement.rejected", "purchase_order", order.id, {"order_no": order.order_no}, reason=payload.comment)
    session.flush()
    out = _order_out(session, order)
    session.commit()
    return out


def cancel_order(session: Session, principal: Principal, project_id: uuid.UUID, order_id: uuid.UUID) -> OrderOut:
    order = session.execute(select(PurchaseOrder).where(PurchaseOrder.id == order_id, PurchaseOrder.tenant_id == principal.tenant_id, PurchaseOrder.project_id == project_id).with_for_update()).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Purchase order not found")
    if order.status not in ("draft", "submitted", "approved"):
        raise ConflictError("Order cannot be cancelled in current status", code="invalid_status")
    if order.status == "approved":
        for item in session.execute(select(PurchaseOrderItem).where(PurchaseOrderItem.order_id == order.id)).scalars():
            remaining = q4(item.quantity - item.received_quantity)
            if remaining > 0:
                item.cancelled_quantity = q4(item.cancelled_quantity + remaining)
            ledger.adjust_commitment(
                session, tenant_id=principal.tenant_id, source_domain="purchase_order",
                source_id=order.id, source_line_id=item.id,
                amount=q2(item.received_quantity * item.unit_price),
                source_version=order.change_version, actor_id=principal.user_id,
            )
            ledger.close_commitment(
                session, tenant_id=principal.tenant_id, source_domain="purchase_order",
                source_id=order.id, source_line_id=item.id, actor_id=principal.user_id, cancelled=True,
            )
    order.status = "cancelled"
    audit(session, principal, "procurement.reversed", "purchase_order", order.id, {"order_no": order.order_no, "action": "cancelled"})
    session.flush()
    out = _order_out(session, order)
    session.commit()
    return out


def close_order(session: Session, principal: Principal, project_id: uuid.UUID, order_id: uuid.UUID) -> OrderOut:
    order = session.execute(select(PurchaseOrder).where(PurchaseOrder.id == order_id, PurchaseOrder.tenant_id == principal.tenant_id, PurchaseOrder.project_id == project_id).with_for_update()).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Purchase order not found")
    if order.status != "approved":
        raise ConflictError("Only approved orders can be closed", code="invalid_status")
    for item in session.execute(select(PurchaseOrderItem).where(PurchaseOrderItem.order_id == order.id)).scalars():
        remaining = q4(item.quantity - item.received_quantity - item.cancelled_quantity)
        if remaining > 0:
            item.cancelled_quantity = q4(item.cancelled_quantity + remaining)
            ledger.adjust_commitment(
                session, tenant_id=principal.tenant_id, source_domain="purchase_order",
                source_id=order.id, source_line_id=item.id,
                amount=q2(item.received_quantity * item.unit_price),
                source_version=order.change_version, actor_id=principal.user_id,
            )
        ledger.close_commitment(
            session, tenant_id=principal.tenant_id, source_domain="purchase_order",
            source_id=order.id, source_line_id=item.id, actor_id=principal.user_id,
        )
    order.status = "closed"
    audit(session, principal, "procurement.updated", "purchase_order", order.id, {"order_no": order.order_no, "action": "closed"})
    session.flush()
    out = _order_out(session, order)
    session.commit()
    return out


def create_order_change(session: Session, principal: Principal, project_id: uuid.UUID, order_id: uuid.UUID, payload: OrderChangeCreate) -> OrderChangeOut:
    order = session.execute(select(PurchaseOrder).where(PurchaseOrder.id == order_id, PurchaseOrder.tenant_id == principal.tenant_id, PurchaseOrder.project_id == project_id)).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Purchase order not found")
    if order.status not in ("draft", "submitted", "approved"):
        raise ConflictError("Order cannot be changed in current status", code="invalid_status")
    items = session.execute(select(PurchaseOrderItem).where(PurchaseOrderItem.order_id == order.id)).scalars().all()
    by_id = {i.id: i for i in items}
    after: dict[uuid.UUID, dict[str, Any]] = {i.id: {"quantity": str(i.quantity), "unit_price": str(i.unit_price)} for i in items}
    delta_total = ZERO
    for c in payload.items:
        if c.order_item_id is None:
            raise ValidationError("order_item_id is required", code="invalid_change_item")
        item = by_id.get(c.order_item_id)
        if item is None:
            raise NotFoundError("Purchase order item not found")
        new_q = q4(c.new_quantity if c.new_quantity is not None else item.quantity)
        new_p = q4(c.new_unit_price if c.new_unit_price is not None else item.unit_price)
        if new_q <= 0 or new_p < 0:
            raise ValidationError("Invalid changed quantity/price", code="invalid_values")
        if new_q < q4(item.received_quantity + item.cancelled_quantity):
            raise ConflictError("Changed quantity cannot be below received/cancelled quantity", code="quantity_below_received")
        delta_total = q2(delta_total + (_item_amount(new_q, new_p) - item.amount))
        after[item.id] = {"quantity": str(new_q), "unit_price": str(new_p)}
        # stash on item after approval snapshot
        item._pending_new_q = new_q  # type: ignore[attr-defined]
        item._pending_new_p = new_p  # type: ignore[attr-defined]
    # Store the requested changes in the change row snapshot to be applied at approval.
    before = {i.id: {"quantity": str(i.quantity), "unit_price": str(i.unit_price)} for i in items}
    ordered_after = {i.id: {"quantity": str(getattr(i, "_pending_new_q", i.quantity)), "unit_price": str(getattr(i, "_pending_new_p", i.unit_price))} for i in items}
    # Remove transient attributes; approval reads snapshots.
    for i in items:
        for attr in ("_pending_new_q", "_pending_new_p"):
            if hasattr(i, attr):
                delattr(i, attr)
    change_no = f"POC-{uuid.uuid4().hex[:10].upper()}"
    change = PurchaseOrderChange(
        tenant_id=principal.tenant_id, project_id=project_id, order_id=order.id,
        change_no=change_no, reason=payload.reason, amount_delta=delta_total,
        status="draft",
        before_snapshot={str(k): v for k, v in before.items()},
        after_snapshot={str(k): v for k, v in ordered_after.items()},
        created_by=principal.user_id,
    )
    session.add(change)
    session.flush()
    audit(session, principal, "procurement.updated", "purchase_order_change", change.id, {"change_no": change_no, "amount_delta": str(delta_total)})
    out = OrderChangeOut.model_validate(change)
    session.commit()
    return out


def list_order_changes(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, order_id: uuid.UUID, params: PageParams) -> tuple[list[OrderChangeOut], int]:
    order = session.execute(select(PurchaseOrder).where(PurchaseOrder.id == order_id, PurchaseOrder.tenant_id == tenant_id, PurchaseOrder.project_id == project_id)).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Purchase order not found")
    stmt = select(PurchaseOrderChange).where(PurchaseOrderChange.order_id == order.id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(PurchaseOrderChange.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [OrderChangeOut.model_validate(r) for r in rows], int(total)


def submit_order_change(session: Session, principal: Principal, project_id: uuid.UUID, order_id: uuid.UUID, change_id: uuid.UUID) -> OrderChangeOut:
    change = session.execute(select(PurchaseOrderChange).where(PurchaseOrderChange.id == change_id, PurchaseOrderChange.order_id == order_id, PurchaseOrderChange.tenant_id == principal.tenant_id, PurchaseOrderChange.project_id == project_id).with_for_update()).scalar_one_or_none()
    if change is None:
        raise NotFoundError("Order change not found")
    if change.status != "draft":
        raise ConflictError("Only draft changes can be submitted", code="invalid_status")
    change.status = "submitted"
    change.submitted_by = principal.user_id
    change.submitted_at = _now()
    session.flush()
    out = OrderChangeOut.model_validate(change)
    session.commit()
    return out


def review_order_change(session: Session, principal: Principal, project_id: uuid.UUID, order_id: uuid.UUID, change_id: uuid.UUID, payload: ReviewRequest) -> OrderChangeOut:
    order_ref = session.execute(select(PurchaseOrderChange).where(PurchaseOrderChange.id == change_id, PurchaseOrderChange.order_id == order_id, PurchaseOrderChange.tenant_id == principal.tenant_id, PurchaseOrderChange.project_id == project_id)).scalar_one_or_none()
    if order_ref is None:
        raise NotFoundError("Order change not found")
    order = session.execute(select(PurchaseOrder).where(PurchaseOrder.id == order_ref.order_id).with_for_update()).scalar_one()
    change = session.execute(select(PurchaseOrderChange).where(PurchaseOrderChange.id == change_id).with_for_update()).scalar_one()
    if change.status != "submitted":
        raise ConflictError("Only submitted changes can be reviewed", code="invalid_status")
    forbid_self_review(change.submitted_by, principal.user_id)
    change.reviewed_by = principal.user_id
    change.reviewed_at = _now()
    change.review_comment = payload.comment
    if not payload.approve:
        change.status = "rejected"
        audit(session, principal, "procurement.rejected", "purchase_order_change", change.id, {"change_no": change.change_no}, reason=payload.comment)
        session.flush()
        out = OrderChangeOut.model_validate(change)
        session.commit()
        return out
    items = {str(i.id): i for i in session.execute(select(PurchaseOrderItem).where(PurchaseOrderItem.order_id == order.id)).scalars().all()}
    total = ZERO
    category = category_by_code(session, principal.tenant_id, "MATERIAL")
    for item_id, after in change.after_snapshot.items():
        item = items.get(str(item_id))
        if item is None:
            continue
        after_vals = after if isinstance(after, dict) else {}
        new_q = q4(Decimal(str(after_vals["quantity"])))
        new_p = q4(Decimal(str(after_vals["unit_price"])))
        if new_q < q4(item.received_quantity + item.cancelled_quantity):
            raise ConflictError("Changed quantity cannot be below received/cancelled quantity", code="quantity_below_received")
        item.quantity = new_q
        item.unit_price = new_p
        item.amount = _item_amount(new_q, new_p)
        total = q2(total + item.amount)
        if order.status == "approved":
            ledger.adjust_commitment(
                session, tenant_id=principal.tenant_id, source_domain="purchase_order",
                source_id=order.id, source_line_id=item.id, amount=item.amount,
                source_version=order.change_version + 1, actor_id=principal.user_id,
                cost_category_id=category.id, wbs_node_id=item.wbs_node_id,
            )
    order.order_amount = total
    order.change_version = order.change_version + 1
    change.status = "approved"
    change.effective_at = change.reviewed_at
    audit(session, principal, "procurement.approved", "purchase_order_change", change.id, {"change_no": change.change_no, "amount_delta": str(change.amount_delta), "order_amount": str(total)}, reason=payload.comment)
    session.flush()
    out = OrderChangeOut.model_validate(change)
    session.commit()
    return out


# --- receipts --------------------------------------------------------------


def _receipt_out(session: Session, receipt: PurchaseReceipt) -> ReceiptOut:
    items = session.execute(select(PurchaseReceiptItem).where(PurchaseReceiptItem.receipt_id == receipt.id)).scalars().all()
    out = ReceiptOut.model_validate(receipt)
    out.items = [ReceiptItemOut.model_validate(i) for i in items]
    return out


def create_receipt(
    session: Session, principal: Principal, project_id: uuid.UUID, payload: ReceiptCreate,
    *, idempotency_key: str | None = None,
) -> ReceiptOut:
    fp_payload = payload.model_dump(mode="json")
    existing = check_idempotency(session, PurchaseReceipt, tenant_id=principal.tenant_id, idempotency_key=idempotency_key, request_payload=fp_payload, resource_label="purchase receipt")
    if existing is not None:
        return _receipt_out(session, existing)
    ref = session.execute(select(PurchaseReceipt).where(PurchaseReceipt.tenant_id == principal.tenant_id, PurchaseReceipt.project_id == project_id, PurchaseReceipt.order_id == payload.order_id).limit(1)).scalar_one_or_none()
    del ref
    order_ref = session.execute(select(PurchaseOrder.id).where(PurchaseOrder.id == payload.order_id, PurchaseOrder.tenant_id == principal.tenant_id, PurchaseOrder.project_id == project_id)).scalar_one_or_none()
    if order_ref is None:
        raise NotFoundError("Purchase order not found")
    order = session.execute(select(PurchaseOrder).where(PurchaseOrder.id == payload.order_id).with_for_update()).scalar_one()
    if order.status != "approved":
        raise ConflictError("Only approved purchase orders can be received", code="order_not_approved")
    items_sorted = sorted(payload.items, key=lambda i: str(i.order_item_id))
    if len({i.order_item_id for i in items_sorted}) != len(items_sorted):
        raise ValidationError("Duplicate order_item_id in receipt", code="duplicate_receipt_item")
    order_items = {
        i.id: i for i in session.execute(
            select(PurchaseOrderItem).where(PurchaseOrderItem.order_id == order.id, PurchaseOrderItem.tenant_id == principal.tenant_id).order_by(PurchaseOrderItem.id).with_for_update()
        ).scalars().all()
    }
    original_total = order.order_amount
    receipt = PurchaseReceipt(
        tenant_id=principal.tenant_id, project_id=project_id,
        receipt_no=f"PCR-{uuid.uuid4().hex[:12].upper()}", order_id=order.id,
        supplier_partner_id=order.supplier_partner_id, warehouse_id=payload.warehouse_id,
        status="posted", received_at=payload.received_at, note=payload.note,
        idempotency_key=idempotency_key,
        request_fingerprint=fingerprint(fp_payload) if idempotency_key else None,
        posted_by=principal.user_id,
    )
    session.add(receipt)
    session.flush()
    category = category_by_code(session, principal.tenant_id, "MATERIAL")
    payable_lines: list[dict[str, Any]] = []
    for req in items_sorted:
        item = order_items.get(req.order_item_id)
        if item is None:
            raise NotFoundError("Purchase order item not found")
        if q4(req.quantity) <= 0:
            raise ValidationError("Receipt quantity must be positive", code="non_positive_quantity")
        remaining = q4(item.quantity - item.received_quantity - item.cancelled_quantity)
        if q4(req.quantity) > remaining:
            raise ConflictError("Receipt quantity exceeds remaining order quantity", code="over_receipt", details={"remaining": str(remaining), "requested": str(req.quantity)})
        if item.material_id is None:
            raise ValidationError("Order item has no material for stock receipt", code="material_required")
        receipt_item = PurchaseReceiptItem(
            tenant_id=principal.tenant_id, project_id=project_id, receipt_id=receipt.id,
            order_item_id=item.id, material_id=item.material_id, quantity=q4(req.quantity),
            unit=item.unit, unit_price=item.unit_price,
            amount=_item_amount(req.quantity, item.unit_price),
            wbs_node_id=item.wbs_node_id, task_id=item.task_id, returned_quantity=ZERO,
        )
        session.add(receipt_item)
        item.received_quantity = q4(item.received_quantity + q4(req.quantity))
        session.flush()
        materials_service.receive_from_purchase(
            session, principal=principal, project_id=project_id,
            purchase_receipt_id=receipt.id, purchase_receipt_item_id=receipt_item.id,
            warehouse_id=payload.warehouse_id, material_id=item.material_id,
            quantity=q4(req.quantity), unit_cost=item.unit_price, occurred_at=payload.received_at,
        )
        audit(session, principal, "procurement.received", "purchase_receipt", receipt.id, {"receipt_no": receipt.receipt_no, "order_id": str(order.id), "order_item_id": str(item.id), "quantity": str(req.quantity), "amount": str(receipt_item.amount)})
        # fulfilment and payable per line
        ledger.fulfil_commitment(
            session, tenant_id=principal.tenant_id, source_domain="purchase_order",
            source_id=order.id, source_line_id=item.id, delta_amount=receipt_item.amount,
            actor_id=principal.user_id,
        )
        payable_lines.append({
            "source_line_id": receipt_item.id,
            "amount": receipt_item.amount,
            "description": f"{order.order_no} / {item.item_name}",
            "due_date": payload.received_at,
        })
    # Update order total to reflect remaining commitment (received + cancelled excluded).
    # Keep order_amount as approved/current contract total; commitment ledger tracks fulfilled.
    del original_total
    due = payload.received_at
    payables_service.create_payable(
        session, principal=principal, project_id=project_id,
        counterparty_id=order.supplier_partner_id, currency=order.currency,
        source_domain="purchase_receipt", source_id=receipt.id,
        source_document_no=receipt.receipt_no, cost_category_id=category.id,
        lines=payable_lines, due_date=due, description=f"采购验收 {receipt.receipt_no}",
    )
    # Auto-close order when nothing remains unreceived/un-cancelled.
    remaining_any = q4(sum((i.quantity - i.received_quantity - i.cancelled_quantity for i in order_items.values()), ZERO))
    if remaining_any == 0:
        order.status = "closed"
    session.flush()
    out = _receipt_out(session, receipt)
    session.commit()
    return out


def list_receipts(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams, *, order_id: uuid.UUID | None = None, status_filter: str | None = None) -> tuple[list[ReceiptOut], int]:
    stmt = select(PurchaseReceipt).where(PurchaseReceipt.tenant_id == tenant_id, PurchaseReceipt.project_id == project_id)
    if order_id:
        stmt = stmt.where(PurchaseReceipt.order_id == order_id)
    if status_filter:
        stmt = stmt.where(PurchaseReceipt.status == status_filter)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(PurchaseReceipt.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [_receipt_out(session, r) for r in rows], int(total)


def get_receipt(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, receipt_id: uuid.UUID) -> ReceiptOut:
    row = session.execute(select(PurchaseReceipt).where(PurchaseReceipt.id == receipt_id, PurchaseReceipt.tenant_id == tenant_id, PurchaseReceipt.project_id == project_id)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Purchase receipt not found")
    return _receipt_out(session, row)


def reverse_receipt(session: Session, principal: Principal, project_id: uuid.UUID, receipt_id: uuid.UUID, reason: str) -> ReceiptOut:
    ref = session.execute(select(PurchaseReceipt).where(PurchaseReceipt.id == receipt_id, PurchaseReceipt.tenant_id == principal.tenant_id, PurchaseReceipt.project_id == project_id)).scalar_one_or_none()
    if ref is None:
        raise NotFoundError("Purchase receipt not found")
    order = session.execute(select(PurchaseOrder).where(PurchaseOrder.id == ref.order_id).with_for_update()).scalar_one()
    receipt = session.execute(select(PurchaseReceipt).where(PurchaseReceipt.id == receipt_id).with_for_update()).scalar_one()
    if receipt.status != "posted":
        raise ConflictError("Only posted receipts can be reversed", code="invalid_status")
    items = session.execute(select(PurchaseReceiptItem).where(PurchaseReceiptItem.receipt_id == receipt.id).order_by(PurchaseReceiptItem.id).with_for_update()).scalars().all()
    # check payable has no paid amount
    payable = session.execute(select(__import__("app.modules.payables.models", fromlist=["AccountPayable"]).AccountPayable).where(__import__("app.modules.payables.models", fromlist=["AccountPayable"]).AccountPayable.tenant_id == principal.tenant_id, __import__("app.modules.payables.models", fromlist=["AccountPayable"]).AccountPayable.source_domain == "purchase_receipt", __import__("app.modules.payables.models", fromlist=["AccountPayable"]).AccountPayable.source_id == receipt.id)).scalar_one_or_none()
    if payable is not None and q2(payable.paid_amount) > 0:
        raise ConflictError("Payable has payments; reverse payments first", code="payable_has_payments")
    for item in items:
        if q4(item.returned_quantity) > 0:
            raise ConflictError("Receipt item already returned", code="already_returned")
        order_item = session.execute(select(PurchaseOrderItem).where(PurchaseOrderItem.id == item.order_item_id).with_for_update()).scalar_one()
        order_item.received_quantity = q4(order_item.received_quantity - item.quantity)
        materials_service.reverse_purchase_receipt_item(
            session, principal=principal, purchase_receipt_id=receipt.id,
            purchase_receipt_item_id=item.id, quantity=item.quantity,
            occurred_at=date.today(), reason=reason, source_id=receipt.id, source_line_id=item.id,
        )
        ledger.fulfil_commitment(
            session, tenant_id=principal.tenant_id, source_domain="purchase_order",
            source_id=order.id, source_line_id=item.order_item_id, delta_amount=-item.amount,
            actor_id=principal.user_id,
        )
    if payable is not None:
        payable.status = "cancelled"
        for pi in session.execute(select(__import__("app.modules.payables.models", fromlist=["PayableItem"]).PayableItem).where(__import__("app.modules.payables.models", fromlist=["PayableItem"]).PayableItem.payable_id == payable.id)).scalars():
            pi.status = "cancelled"
    receipt.status = "reversed"
    receipt.reversed_at = _now()
    receipt.reversed_by = principal.user_id
    receipt.reversal_reason = reason
    if order.status == "closed":
        order.status = "approved"
    audit(session, principal, "procurement.reversed", "purchase_receipt", receipt.id, {"receipt_no": receipt.receipt_no, "reason": reason})
    session.flush()
    out = _receipt_out(session, receipt)
    session.commit()
    return out


def create_return(session: Session, principal: Principal, project_id: uuid.UUID, payload: ReturnCreate) -> ReturnOut:
    receipt_ref = session.execute(select(PurchaseReceipt).where(PurchaseReceipt.id == payload.receipt_id, PurchaseReceipt.tenant_id == principal.tenant_id, PurchaseReceipt.project_id == project_id)).scalar_one_or_none()
    if receipt_ref is None:
        raise NotFoundError("Purchase receipt not found")
    order = session.execute(select(PurchaseOrder).where(PurchaseOrder.id == receipt_ref.order_id).with_for_update()).scalar_one()
    receipt = session.execute(select(PurchaseReceipt).where(PurchaseReceipt.id == receipt_ref.id).with_for_update()).scalar_one()
    if receipt.status != "posted":
        raise ConflictError("Receipt is not posted", code="invalid_status")
    item = session.execute(select(PurchaseReceiptItem).where(PurchaseReceiptItem.id == payload.receipt_item_id, PurchaseReceiptItem.receipt_id == receipt.id).with_for_update()).scalar_one_or_none()
    if item is None:
        raise NotFoundError("Purchase receipt item not found")
    remaining = q4(item.quantity - item.returned_quantity)
    if payload.quantity <= 0 or payload.quantity > remaining:
        raise ConflictError("Return quantity exceeds returnable quantity", code="over_return", details={"returnable": str(remaining)})
    amount = _item_amount(payload.quantity, item.unit_price)
    ret = PurchaseReturn(
        tenant_id=principal.tenant_id, project_id=project_id,
        return_no=f"PRT-{uuid.uuid4().hex[:12].upper()}", receipt_id=receipt.id,
        receipt_item_id=item.id, order_id=order.id, warehouse_id=receipt.warehouse_id,
        quantity=q4(payload.quantity), unit_price=item.unit_price, amount=amount,
        reason=payload.reason, status="posted", created_by=principal.user_id,
    )
    session.add(ret)
    session.flush()
    item.returned_quantity = q4(item.returned_quantity + q4(payload.quantity))
    order_item = session.execute(select(PurchaseOrderItem).where(PurchaseOrderItem.id == item.order_item_id).with_for_update()).scalar_one()
    order_item.received_quantity = q4(order_item.received_quantity - q4(payload.quantity))
    materials_service.reverse_purchase_receipt_item(
        session, principal=principal, purchase_receipt_id=receipt.id,
        purchase_receipt_item_id=item.id, quantity=q4(payload.quantity),
        occurred_at=date.today(), reason=payload.reason, source_id=ret.id, source_line_id=item.id,
    )
    ledger.fulfil_commitment(
        session, tenant_id=principal.tenant_id, source_domain="purchase_order",
        source_id=order.id, source_line_id=item.order_item_id, delta_amount=-amount,
        actor_id=principal.user_id,
    )
    # Reduce the payable remaining amount (create reversal-like adjustment via payable item reduction)
    from app.modules.payables.models import AccountPayable, PayableItem
    payable = session.execute(select(AccountPayable).where(AccountPayable.tenant_id == principal.tenant_id, AccountPayable.source_domain == "purchase_receipt", AccountPayable.source_id == receipt.id)).scalar_one_or_none()
    if payable is not None and payable.status != "cancelled":
        pi = session.execute(select(PayableItem).where(PayableItem.payable_id == payable.id, PayableItem.source_line_id == item.id).with_for_update()).scalar_one_or_none()
        if pi is not None:
            if amount > q2(pi.amount - pi.paid_amount):
                raise ConflictError("Return exceeds payable unpaid amount", code="payable_amount_insufficient")
            pi.amount = q2(pi.amount - amount)
            payable.total_amount = q2(payable.total_amount - amount)
            if pi.amount <= 0 and pi.paid_amount == 0:
                pi.status = "cancelled"
            if payable.total_amount <= 0:
                payable.status = "cancelled"
    audit(session, principal, "procurement.reversed", "purchase_return", ret.id, {"return_no": ret.return_no, "quantity": str(payload.quantity), "amount": str(amount), "reason": payload.reason})
    session.flush()
    out = ReturnOut.model_validate(ret)
    session.commit()
    return out


def list_returns(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams) -> tuple[list[ReturnOut], int]:
    stmt = select(PurchaseReturn).where(PurchaseReturn.tenant_id == tenant_id, PurchaseReturn.project_id == project_id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(PurchaseReturn.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [ReturnOut.model_validate(r) for r in rows], int(total)
