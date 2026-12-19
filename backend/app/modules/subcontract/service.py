"""Subcontract contract, change, measurement and settlement services."""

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
from app.modules.payables import service as payables_service
from app.modules.subcontract.models import (
    Subcontract,
    SubcontractChange,
    SubcontractItem,
    SubcontractMeasurement,
    SubcontractMeasurementItem,
    SubcontractSettlement,
    SubcontractSettlementItem,
)
from app.modules.subcontract.schemas import (
    ChangeCreate,
    ChangeOut,
    MeasurementCreate,
    MeasurementItemOut,
    MeasurementOut,
    ReviewRequest,
    SettlementCreate,
    SettlementItemOut,
    SettlementOut,
    SubCreate,
    SubItemOut,
    SubOut,
    SubUpdate,
)
from app.modules.v010_common import (
    ZERO,
    audit,
    category_by_code,
    ensure_partner,
    forbid_self_review,
    q2,
    q4,
)


def _now() -> datetime:
    return datetime.now(UTC)


def _amount(q: Decimal, p: Decimal) -> Decimal:
    return q2(q4(q) * q4(p))


# --- contracts -------------------------------------------------------------


def _sub_out(session: Session, sub: Subcontract) -> SubOut:
    items = session.execute(select(SubcontractItem).where(SubcontractItem.subcontract_id == sub.id).order_by(SubcontractItem.line_no)).scalars().all()
    out = SubOut.model_validate(sub)
    out.items = [SubItemOut.model_validate(i) for i in items]
    return out


def _build_items(principal: Principal, project_id: uuid.UUID, items_in: list[Any]) -> tuple[Decimal, list[SubcontractItem]]:
    total = ZERO
    items: list[SubcontractItem] = []
    for idx, item in enumerate(items_in, start=1):
        if item.quantity <= 0 or item.unit_price < 0:
            raise ValidationError("Invalid quantity/price", code="invalid_values")
        amount = _amount(item.quantity, item.unit_price)
        total += amount
        items.append(SubcontractItem(
            tenant_id=principal.tenant_id, project_id=project_id, line_no=idx,
            item_name=item.item_name, spec=item.spec, unit=item.unit,
            quantity=q4(item.quantity), unit_price=q4(item.unit_price), amount=amount,
            wbs_node_id=item.wbs_node_id, quantity_item_id=item.quantity_item_id, task_id=item.task_id,
            confirmed_quantity=ZERO, settled_quantity=ZERO,
        ))
    return q2(total), items


def create_subcontract(session: Session, principal: Principal, project_id: uuid.UUID, payload: SubCreate) -> SubOut:
    partner = ensure_partner(session, principal.tenant_id, payload.subcontractor_partner_id, ("subcontractor",))
    if partner.partner_category != "subcontractor":
        raise ValidationError("Partner must be a subcontractor", code="partner_category_mismatch")
    no = payload.subcontract_no or f"SC-{uuid.uuid4().hex[:12].upper()}"
    if session.execute(select(Subcontract.id).where(Subcontract.tenant_id == principal.tenant_id, Subcontract.project_id == project_id, Subcontract.subcontract_no == no)).scalar_one_or_none():
        raise ConflictError("Subcontract number exists", code="subcontract_no_exists")
    total, items = _build_items(principal, project_id, payload.items)
    sub = Subcontract(
        tenant_id=principal.tenant_id, project_id=project_id, subcontract_no=no,
        subcontractor_partner_id=payload.subcontractor_partner_id, subcontract_name=payload.subcontract_name,
        scope_description=payload.scope_description, contract_amount=total,
        currency=payload.currency, tax_included=payload.tax_included,
        start_date=payload.start_date, end_date=payload.end_date, payment_terms=payload.payment_terms,
        status="draft", created_by=principal.user_id,
    )
    session.add(sub)
    session.flush()
    for item in items:
        item.subcontract_id = sub.id
        session.add(item)
    session.flush()
    audit(session, principal, "subcontract.created", "subcontract", sub.id, {"subcontract_no": no, "contract_amount": str(total)})
    out = _sub_out(session, sub)
    session.commit()
    return out


def list_subcontracts(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams, *, status_filter: str | None = None, partner_id: uuid.UUID | None = None, keyword: str | None = None) -> tuple[list[SubOut], int]:
    stmt = select(Subcontract).where(Subcontract.tenant_id == tenant_id, Subcontract.project_id == project_id)
    if status_filter:
        stmt = stmt.where(Subcontract.status == status_filter)
    if partner_id:
        stmt = stmt.where(Subcontract.subcontractor_partner_id == partner_id)
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(or_(Subcontract.subcontract_no.ilike(like), Subcontract.subcontract_name.ilike(like)))
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(Subcontract.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [_sub_out(session, r) for r in rows], int(total)


def get_subcontract(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, sub_id: uuid.UUID) -> SubOut:
    sub = session.execute(select(Subcontract).where(Subcontract.id == sub_id, Subcontract.tenant_id == tenant_id, Subcontract.project_id == project_id)).scalar_one_or_none()
    if sub is None:
        raise NotFoundError("Subcontract not found")
    return _sub_out(session, sub)


def update_subcontract(session: Session, principal: Principal, project_id: uuid.UUID, sub_id: uuid.UUID, payload: SubUpdate) -> SubOut:
    sub = session.execute(select(Subcontract).where(Subcontract.id == sub_id, Subcontract.tenant_id == principal.tenant_id, Subcontract.project_id == project_id).with_for_update()).scalar_one_or_none()
    if sub is None:
        raise NotFoundError("Subcontract not found")
    if sub.status != "draft":
        raise ConflictError("Only draft subcontracts can be edited", code="invalid_status")
    data = payload.model_dump(exclude_unset=True)
    for f in ("subcontract_name", "scope_description", "end_date", "payment_terms"):
        if f in data:
            setattr(sub, f, data[f])
    if payload.items is not None:
        for old in session.execute(select(SubcontractItem).where(SubcontractItem.subcontract_id == sub.id)).scalars():
            session.delete(old)
        session.flush()
        total, items = _build_items(principal, project_id, payload.items)
        for item in items:
            item.subcontract_id = sub.id
            session.add(item)
        sub.contract_amount = total
    session.flush()
    audit(session, principal, "subcontract.updated", "subcontract", sub.id, {"subcontract_no": sub.subcontract_no})
    out = _sub_out(session, sub)
    session.commit()
    return out


def submit_subcontract(session: Session, principal: Principal, project_id: uuid.UUID, sub_id: uuid.UUID) -> SubOut:
    sub = session.execute(select(Subcontract).where(Subcontract.id == sub_id, Subcontract.tenant_id == principal.tenant_id, Subcontract.project_id == project_id).with_for_update()).scalar_one_or_none()
    if sub is None:
        raise NotFoundError("Subcontract not found")
    if sub.status != "draft":
        raise ConflictError("Only draft subcontracts can be submitted", code="invalid_status")
    sub.status = "submitted"
    sub.submitted_by = principal.user_id
    sub.submitted_at = _now()
    audit(session, principal, "subcontract.submitted", "subcontract", sub.id, {"subcontract_no": sub.subcontract_no})
    session.flush()
    out = _sub_out(session, sub)
    session.commit()
    return out


def review_subcontract(session: Session, principal: Principal, project_id: uuid.UUID, sub_id: uuid.UUID, payload: ReviewRequest) -> SubOut:
    sub = session.execute(select(Subcontract).where(Subcontract.id == sub_id, Subcontract.tenant_id == principal.tenant_id, Subcontract.project_id == project_id).with_for_update()).scalar_one_or_none()
    if sub is None:
        raise NotFoundError("Subcontract not found")
    if sub.status != "submitted":
        raise ConflictError("Only submitted subcontracts can be reviewed", code="invalid_status")
    forbid_self_review(sub.submitted_by, principal.user_id)
    sub.reviewed_by = principal.user_id
    sub.reviewed_at = _now()
    sub.review_comment = payload.comment
    if payload.approve:
        sub.status = "approved"
        category = category_by_code(session, principal.tenant_id, "SUBCONTRACT")
        for item in session.execute(select(SubcontractItem).where(SubcontractItem.subcontract_id == sub.id)).scalars():
            ledger.post_commitment(
                session, tenant_id=principal.tenant_id, project_id=project_id,
                source_domain="subcontract", source_id=sub.id, source_line_id=item.id,
                source_version=sub.change_version, cost_category_id=category.id,
                wbs_node_id=item.wbs_node_id, amount=item.amount, currency=sub.currency,
                actor_id=principal.user_id, fulfilled_basis="settlement",
            )
        audit(session, principal, "subcontract.approved", "subcontract", sub.id, {"subcontract_no": sub.subcontract_no, "contract_amount": str(sub.contract_amount)}, reason=payload.comment)
    else:
        sub.status = "rejected"
        audit(session, principal, "subcontract.rejected", "subcontract", sub.id, {"subcontract_no": sub.subcontract_no}, reason=payload.comment)
    session.flush()
    out = _sub_out(session, sub)
    session.commit()
    return out


def terminate_subcontract(session: Session, principal: Principal, project_id: uuid.UUID, sub_id: uuid.UUID) -> SubOut:
    sub = session.execute(select(Subcontract).where(Subcontract.id == sub_id, Subcontract.tenant_id == principal.tenant_id, Subcontract.project_id == project_id).with_for_update()).scalar_one_or_none()
    if sub is None:
        raise NotFoundError("Subcontract not found")
    if sub.status not in ("approved",):
        raise ConflictError("Only approved subcontracts can be terminated", code="invalid_status")
    sub.status = "terminated"
    for item in session.execute(select(SubcontractItem).where(SubcontractItem.subcontract_id == sub.id)).scalars():
        ledger.close_commitment(session, tenant_id=principal.tenant_id, source_domain="subcontract", source_id=sub.id, source_line_id=item.id, actor_id=principal.user_id, cancelled=True)
    audit(session, principal, "subcontract.terminated", "subcontract", sub.id, {"subcontract_no": sub.subcontract_no})
    session.flush()
    out = _sub_out(session, sub)
    session.commit()
    return out


def create_change(session: Session, principal: Principal, project_id: uuid.UUID, sub_id: uuid.UUID, payload: ChangeCreate) -> ChangeOut:
    sub = session.execute(select(Subcontract).where(Subcontract.id == sub_id, Subcontract.tenant_id == principal.tenant_id, Subcontract.project_id == project_id)).scalar_one_or_none()
    if sub is None:
        raise NotFoundError("Subcontract not found")
    if sub.status not in ("draft", "submitted", "approved"):
        raise ConflictError("Subcontract cannot be changed in current status", code="invalid_status")
    items = session.execute(select(SubcontractItem).where(SubcontractItem.subcontract_id == sub.id)).scalars().all()
    by_id = {i.id: i for i in items}
    before = {str(i.id): {"quantity": str(i.quantity), "unit_price": str(i.unit_price)} for i in items}
    after = dict(before)
    delta = ZERO
    for c in payload.items:
        item = by_id.get(c.subcontract_item_id)
        if item is None:
            raise NotFoundError("Subcontract item not found")
        nq = q4(c.new_quantity if c.new_quantity is not None else item.quantity)
        np_ = q4(c.new_unit_price if c.new_unit_price is not None else item.unit_price)
        if nq <= 0 or np_ < 0:
            raise ValidationError("Invalid quantity/price", code="invalid_values")
        if nq < q4(item.confirmed_quantity):
            raise ConflictError("Changed quantity cannot be below confirmed quantity", code="quantity_below_confirmed")
        delta = q2(delta + (_amount(nq, np_) - item.amount))
        after[str(item.id)] = {"quantity": str(nq), "unit_price": str(np_)}
    change = SubcontractChange(
        tenant_id=principal.tenant_id, project_id=project_id, subcontract_id=sub.id,
        change_no=f"SCC-{uuid.uuid4().hex[:10].upper()}", reason=payload.reason,
        amount_delta=delta, status="draft", before_snapshot=before, after_snapshot=after,
        created_by=principal.user_id,
    )
    session.add(change)
    session.flush()
    audit(session, principal, "subcontract.updated", "subcontract_change", change.id, {"change_no": change.change_no, "amount_delta": str(delta)})
    out = ChangeOut.model_validate(change)
    session.commit()
    return out


def list_changes(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, sub_id: uuid.UUID, params: PageParams) -> tuple[list[ChangeOut], int]:
    sub = session.execute(select(Subcontract).where(Subcontract.id == sub_id, Subcontract.tenant_id == tenant_id, Subcontract.project_id == project_id)).scalar_one_or_none()
    if sub is None:
        raise NotFoundError("Subcontract not found")
    stmt = select(SubcontractChange).where(SubcontractChange.subcontract_id == sub.id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(SubcontractChange.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [ChangeOut.model_validate(r) for r in rows], int(total)


def submit_change(session: Session, principal: Principal, project_id: uuid.UUID, sub_id: uuid.UUID, change_id: uuid.UUID) -> ChangeOut:
    change = session.execute(select(SubcontractChange).where(SubcontractChange.id == change_id, SubcontractChange.subcontract_id == sub_id, SubcontractChange.tenant_id == principal.tenant_id, SubcontractChange.project_id == project_id).with_for_update()).scalar_one_or_none()
    if change is None:
        raise NotFoundError("Subcontract change not found")
    if change.status != "draft":
        raise ConflictError("Only draft changes can be submitted", code="invalid_status")
    change.status = "submitted"
    change.submitted_by = principal.user_id
    change.submitted_at = _now()
    session.flush()
    out = ChangeOut.model_validate(change)
    session.commit()
    return out


def review_change(session: Session, principal: Principal, project_id: uuid.UUID, sub_id: uuid.UUID, change_id: uuid.UUID, payload: ReviewRequest) -> ChangeOut:
    ref = session.execute(select(SubcontractChange).where(SubcontractChange.id == change_id, SubcontractChange.subcontract_id == sub_id, SubcontractChange.tenant_id == principal.tenant_id, SubcontractChange.project_id == project_id)).scalar_one_or_none()
    if ref is None:
        raise NotFoundError("Subcontract change not found")
    sub = session.execute(select(Subcontract).where(Subcontract.id == ref.subcontract_id).with_for_update()).scalar_one()
    change = session.execute(select(SubcontractChange).where(SubcontractChange.id == change_id).with_for_update()).scalar_one()
    if change.status != "submitted":
        raise ConflictError("Only submitted changes can be reviewed", code="invalid_status")
    forbid_self_review(change.submitted_by, principal.user_id)
    change.reviewed_by = principal.user_id
    change.reviewed_at = _now()
    change.review_comment = payload.comment
    if not payload.approve:
        change.status = "rejected"
        audit(session, principal, "subcontract.rejected", "subcontract_change", change.id, {"change_no": change.change_no}, reason=payload.comment)
        session.flush()
        out = ChangeOut.model_validate(change)
        session.commit()
        return out
    items = {str(i.id): i for i in session.execute(select(SubcontractItem).where(SubcontractItem.subcontract_id == sub.id)).scalars().all()}
    total = ZERO
    category = category_by_code(session, principal.tenant_id, "SUBCONTRACT")
    for item_id, after in change.after_snapshot.items():
        item = items.get(str(item_id))
        if item is None:
            continue
        after_vals = after if isinstance(after, dict) else {}
        nq = q4(Decimal(str(after_vals["quantity"])))
        np_ = q4(Decimal(str(after_vals["unit_price"])))
        if nq < q4(item.confirmed_quantity):
            raise ConflictError("Changed quantity cannot be below confirmed quantity", code="quantity_below_confirmed")
        item.quantity = nq
        item.unit_price = np_
        item.amount = _amount(nq, np_)
        total = q2(total + item.amount)
        if sub.status == "approved":
            ledger.adjust_commitment(
                session, tenant_id=principal.tenant_id, source_domain="subcontract", source_id=sub.id,
                source_line_id=item.id, amount=item.amount, source_version=sub.change_version + 1,
                actor_id=principal.user_id, cost_category_id=category.id, wbs_node_id=item.wbs_node_id,
            )
    sub.contract_amount = total
    sub.change_version = sub.change_version + 1
    change.status = "approved"
    change.effective_at = change.reviewed_at
    audit(session, principal, "subcontract.approved", "subcontract_change", change.id, {"change_no": change.change_no, "amount_delta": str(change.amount_delta), "contract_amount": str(total)}, reason=payload.comment)
    session.flush()
    out = ChangeOut.model_validate(change)
    session.commit()
    return out


# --- measurements ----------------------------------------------------------


def _measurement_out(session: Session, m: SubcontractMeasurement) -> MeasurementOut:
    items = session.execute(select(SubcontractMeasurementItem).where(SubcontractMeasurementItem.measurement_id == m.id).order_by(SubcontractMeasurementItem.line_no)).scalars().all()
    out = MeasurementOut.model_validate(m)
    out.items = [MeasurementItemOut.model_validate(i) for i in items]
    return out


def create_measurement(session: Session, principal: Principal, project_id: uuid.UUID, payload: MeasurementCreate) -> MeasurementOut:
    sub = session.execute(select(Subcontract).where(Subcontract.id == payload.subcontract_id, Subcontract.tenant_id == principal.tenant_id, Subcontract.project_id == project_id)).scalar_one_or_none()
    if sub is None:
        raise NotFoundError("Subcontract not found")
    if sub.status != "approved":
        raise ConflictError("Subcontract must be approved", code="subcontract_not_approved")
    items = {str(i.id): i for i in session.execute(select(SubcontractItem).where(SubcontractItem.subcontract_id == sub.id)).scalars().all()}
    m = SubcontractMeasurement(
        tenant_id=principal.tenant_id, project_id=project_id, subcontract_id=sub.id,
        measurement_no=f"SCM-{uuid.uuid4().hex[:12].upper()}", measured_date=payload.measured_date or date.today(),
        period_start=payload.period_start, period_end=payload.period_end,
        status="draft", total_amount=ZERO, version=1, created_by=principal.user_id,
    )
    session.add(m)
    session.flush()
    total = ZERO
    for idx, item in enumerate(payload.items, start=1):
        si = items.get(str(item.subcontract_item_id))
        if si is None:
            raise NotFoundError("Subcontract item not found")
        if item.quantity <= 0:
            raise ValidationError("Quantity must be positive", code="non_positive_quantity")
        if not any([item.wbs_node_id, item.quantity_item_id, item.task_id, item.evidence_document_id, item.description]):
            raise ValidationError("Measurement item must reference WBS, quantity, task, evidence or description", code="measurement_traceability_required")
        amount = _amount(item.quantity, si.unit_price)
        total += amount
        session.add(SubcontractMeasurementItem(
            tenant_id=principal.tenant_id, project_id=project_id, measurement_id=m.id, line_no=idx,
            subcontract_item_id=si.id, quantity=q4(item.quantity), unit=si.unit,
            unit_price=si.unit_price, amount=amount, wbs_node_id=item.wbs_node_id,
            quantity_item_id=item.quantity_item_id, task_id=item.task_id,
            evidence_document_id=item.evidence_document_id, description=item.description,
            settled_quantity=ZERO,
        ))
    m.total_amount = q2(total)
    session.flush()
    audit(session, principal, "subcontract.measured", "subcontract_measurement", m.id, {"measurement_no": m.measurement_no, "subcontract_id": str(sub.id), "total_amount": str(m.total_amount), "action": "declared"})
    out = _measurement_out(session, m)
    session.commit()
    return out


def list_measurements(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams, *, subcontract_id: uuid.UUID | None = None, status_filter: str | None = None) -> tuple[list[MeasurementOut], int]:
    stmt = select(SubcontractMeasurement).where(SubcontractMeasurement.tenant_id == tenant_id, SubcontractMeasurement.project_id == project_id)
    if subcontract_id:
        stmt = stmt.where(SubcontractMeasurement.subcontract_id == subcontract_id)
    if status_filter:
        stmt = stmt.where(SubcontractMeasurement.status == status_filter)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(SubcontractMeasurement.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [_measurement_out(session, r) for r in rows], int(total)


def get_measurement(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, measurement_id: uuid.UUID) -> MeasurementOut:
    m = session.execute(select(SubcontractMeasurement).where(SubcontractMeasurement.id == measurement_id, SubcontractMeasurement.tenant_id == tenant_id, SubcontractMeasurement.project_id == project_id)).scalar_one_or_none()
    if m is None:
        raise NotFoundError("Subcontract measurement not found")
    return _measurement_out(session, m)


def submit_measurement(session: Session, principal: Principal, project_id: uuid.UUID, measurement_id: uuid.UUID) -> MeasurementOut:
    m = session.execute(select(SubcontractMeasurement).where(SubcontractMeasurement.id == measurement_id, SubcontractMeasurement.tenant_id == principal.tenant_id, SubcontractMeasurement.project_id == project_id).with_for_update()).scalar_one_or_none()
    if m is None:
        raise NotFoundError("Subcontract measurement not found")
    if m.status != "draft":
        raise ConflictError("Only draft measurements can be submitted", code="invalid_status")
    m.status = "submitted"
    m.submitted_by = principal.user_id
    m.submitted_at = _now()
    audit(session, principal, "subcontract.measured", "subcontract_measurement", m.id, {"measurement_no": m.measurement_no, "action": "submitted"})
    session.flush()
    out = _measurement_out(session, m)
    session.commit()
    return out


def review_measurement(session: Session, principal: Principal, project_id: uuid.UUID, measurement_id: uuid.UUID, payload: ReviewRequest) -> MeasurementOut:
    ref = session.execute(select(SubcontractMeasurement).where(SubcontractMeasurement.id == measurement_id, SubcontractMeasurement.tenant_id == principal.tenant_id, SubcontractMeasurement.project_id == project_id)).scalar_one_or_none()
    if ref is None:
        raise NotFoundError("Subcontract measurement not found")
    sub = session.execute(select(Subcontract).where(Subcontract.id == ref.subcontract_id).with_for_update()).scalar_one()
    m = session.execute(select(SubcontractMeasurement).where(SubcontractMeasurement.id == measurement_id).with_for_update()).scalar_one()
    if m.status != "submitted":
        raise ConflictError("Only submitted measurements can be reviewed", code="invalid_status")
    forbid_self_review(m.submitted_by, principal.user_id)
    m.reviewed_by = principal.user_id
    m.reviewed_at = _now()
    m.review_comment = payload.comment
    if not payload.approve:
        m.status = "rejected"
        audit(session, principal, "subcontract.rejected", "subcontract_measurement", m.id, {"measurement_no": m.measurement_no}, reason=payload.comment)
        session.flush()
        out = _measurement_out(session, m)
        session.commit()
        return out
    m_items = session.execute(select(SubcontractMeasurementItem).where(SubcontractMeasurementItem.measurement_id == m.id)).scalars().all()
    items_locked = {i.id: i for i in session.execute(select(SubcontractItem).where(SubcontractItem.subcontract_id == sub.id).order_by(SubcontractItem.id).with_for_update()).scalars().all()}
    totals: dict[uuid.UUID, Decimal] = {}
    for mi in m_items:
        totals[mi.subcontract_item_id] = q4(totals.get(mi.subcontract_item_id, ZERO) + mi.quantity)
    for item_id, add_qty in totals.items():
        item = items_locked[item_id]
        if q4(item.confirmed_quantity + add_qty) > q4(item.quantity):
            raise ConflictError("Confirmed quantity exceeds contract quantity", code="over_confirmation", details={"remaining": str(q4(item.quantity - item.confirmed_quantity))})
    for item_id, add_qty in totals.items():
        items_locked[item_id].confirmed_quantity = q4(items_locked[item_id].confirmed_quantity + add_qty)
    m.status = "confirmed"
    audit(session, principal, "subcontract.measured", "subcontract_measurement", m.id, {"measurement_no": m.measurement_no, "action": "confirmed", "total_amount": str(m.total_amount)}, reason=payload.comment)
    session.flush()
    out = _measurement_out(session, m)
    session.commit()
    return out


def cancel_measurement(session: Session, principal: Principal, project_id: uuid.UUID, measurement_id: uuid.UUID) -> MeasurementOut:
    m = session.execute(select(SubcontractMeasurement).where(SubcontractMeasurement.id == measurement_id, SubcontractMeasurement.tenant_id == principal.tenant_id, SubcontractMeasurement.project_id == project_id).with_for_update()).scalar_one_or_none()
    if m is None:
        raise NotFoundError("Subcontract measurement not found")
    if m.status not in ("draft", "submitted"):
        raise ConflictError("Only draft/submitted measurements can be cancelled", code="invalid_status")
    m.status = "cancelled"
    audit(session, principal, "subcontract.updated", "subcontract_measurement", m.id, {"measurement_no": m.measurement_no, "action": "cancelled"})
    session.flush()
    out = _measurement_out(session, m)
    session.commit()
    return out


# --- settlements -----------------------------------------------------------


def _settlement_out(session: Session, s: SubcontractSettlement) -> SettlementOut:
    items = session.execute(select(SubcontractSettlementItem).where(SubcontractSettlementItem.settlement_id == s.id).order_by(SubcontractSettlementItem.line_no)).scalars().all()
    out = SettlementOut.model_validate(s)
    out.items = [SettlementItemOut.model_validate(i) for i in items]
    return out


def create_settlement(session: Session, principal: Principal, project_id: uuid.UUID, payload: SettlementCreate) -> SettlementOut:
    sub = session.execute(select(Subcontract).where(Subcontract.id == payload.subcontract_id, Subcontract.tenant_id == principal.tenant_id, Subcontract.project_id == project_id)).scalar_one_or_none()
    if sub is None:
        raise NotFoundError("Subcontract not found")
    if sub.status not in ("approved", "closed"):
        raise ConflictError("Subcontract must be approved", code="subcontract_not_approved")
    settlement = SubcontractSettlement(
        tenant_id=principal.tenant_id, project_id=project_id, subcontract_id=sub.id,
        settlement_no=f"SCS-{uuid.uuid4().hex[:12].upper()}", status="draft",
        settlement_amount=ZERO, reason=payload.reason, created_by=principal.user_id,
    )
    session.add(settlement)
    session.flush()
    total = ZERO
    seen_measurement_items: set[uuid.UUID] = set()
    for idx, line in enumerate(payload.items, start=1):
        mi = session.execute(
            select(SubcontractMeasurementItem)
            .join(SubcontractMeasurement, SubcontractMeasurement.id == SubcontractMeasurementItem.measurement_id)
            .where(
                SubcontractMeasurementItem.id == line.measurement_item_id,
                SubcontractMeasurementItem.tenant_id == principal.tenant_id,
                SubcontractMeasurementItem.project_id == project_id,
                SubcontractMeasurement.subcontract_id == sub.id,
                SubcontractMeasurement.status == "confirmed",
            )
        ).scalar_one_or_none()
        if mi is None:
            raise NotFoundError("Confirmed measurement item not found")
        if mi.id in seen_measurement_items:
            raise ConflictError("Duplicate measurement item in settlement", code="duplicate_settlement_item")
        seen_measurement_items.add(mi.id)
        remaining = q4(mi.quantity - mi.settled_quantity)
        if line.quantity <= 0 or q4(line.quantity) > remaining:
            raise ConflictError("Settlement quantity exceeds unsettled measurement quantity", code="over_settlement", details={"remaining": str(remaining)})
        amount = _amount(line.quantity, mi.unit_price)
        total += amount
        session.add(SubcontractSettlementItem(
            tenant_id=principal.tenant_id, project_id=project_id, settlement_id=settlement.id,
            line_no=idx, subcontract_item_id=mi.subcontract_item_id,
            measurement_item_id=mi.id, quantity=q4(line.quantity),
            unit_price=mi.unit_price, amount=amount, wbs_node_id=mi.wbs_node_id,
        ))
    settlement.settlement_amount = q2(total)
    session.flush()
    audit(session, principal, "subcontract.settled", "subcontract_settlement", settlement.id, {"settlement_no": settlement.settlement_no, "subcontract_id": str(sub.id), "settlement_amount": str(total), "action": "created"})
    out = _settlement_out(session, settlement)
    session.commit()
    return out


def list_settlements(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams, *, subcontract_id: uuid.UUID | None = None, status_filter: str | None = None) -> tuple[list[SettlementOut], int]:
    stmt = select(SubcontractSettlement).where(SubcontractSettlement.tenant_id == tenant_id, SubcontractSettlement.project_id == project_id)
    if subcontract_id:
        stmt = stmt.where(SubcontractSettlement.subcontract_id == subcontract_id)
    if status_filter:
        stmt = stmt.where(SubcontractSettlement.status == status_filter)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(SubcontractSettlement.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [_settlement_out(session, r) for r in rows], int(total)


def get_settlement(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, settlement_id: uuid.UUID) -> SettlementOut:
    row = session.execute(select(SubcontractSettlement).where(SubcontractSettlement.id == settlement_id, SubcontractSettlement.tenant_id == tenant_id, SubcontractSettlement.project_id == project_id)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Subcontract settlement not found")
    return _settlement_out(session, row)


def submit_settlement(session: Session, principal: Principal, project_id: uuid.UUID, settlement_id: uuid.UUID) -> SettlementOut:
    row = session.execute(select(SubcontractSettlement).where(SubcontractSettlement.id == settlement_id, SubcontractSettlement.tenant_id == principal.tenant_id, SubcontractSettlement.project_id == project_id).with_for_update()).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Subcontract settlement not found")
    if row.status != "draft":
        raise ConflictError("Only draft settlements can be submitted", code="invalid_status")
    row.status = "submitted"
    row.submitted_by = principal.user_id
    row.submitted_at = _now()
    audit(session, principal, "subcontract.settled", "subcontract_settlement", row.id, {"settlement_no": row.settlement_no, "action": "submitted"})
    session.flush()
    out = _settlement_out(session, row)
    session.commit()
    return out


def confirm_settlement(session: Session, principal: Principal, project_id: uuid.UUID, settlement_id: uuid.UUID, payload: ReviewRequest) -> SettlementOut:
    ref = session.execute(select(SubcontractSettlement).where(SubcontractSettlement.id == settlement_id, SubcontractSettlement.tenant_id == principal.tenant_id, SubcontractSettlement.project_id == project_id)).scalar_one_or_none()
    if ref is None:
        raise NotFoundError("Subcontract settlement not found")
    sub = session.execute(select(Subcontract).where(Subcontract.id == ref.subcontract_id).with_for_update()).scalar_one()
    row = session.execute(select(SubcontractSettlement).where(SubcontractSettlement.id == settlement_id).with_for_update()).scalar_one()
    if row.status != "submitted":
        raise ConflictError("Only submitted settlements can be reviewed", code="invalid_status")
    forbid_self_review(row.submitted_by, principal.user_id)
    row.reviewed_by = principal.user_id
    row.reviewed_at = _now()
    row.review_comment = payload.comment
    if not payload.approve:
        row.status = "rejected"
        audit(session, principal, "subcontract.rejected", "subcontract_settlement", row.id, {"settlement_no": row.settlement_no}, reason=payload.comment)
        session.flush()
        out = _settlement_out(session, row)
        session.commit()
        return out
    s_items = session.execute(select(SubcontractSettlementItem).where(SubcontractSettlementItem.settlement_id == row.id).order_by(SubcontractSettlementItem.line_no)).scalars().all()
    mi_ids = [i.measurement_item_id for i in s_items]
    measurement_items = {
        mi.id: mi
        for mi in session.execute(
            select(SubcontractMeasurementItem).where(SubcontractMeasurementItem.tenant_id == principal.tenant_id, SubcontractMeasurementItem.id.in_(mi_ids)).order_by(SubcontractMeasurementItem.id).with_for_update()
        ).scalars().all()
    }
    contract_items = {
        ci.id: ci
        for ci in session.execute(select(SubcontractItem).where(SubcontractItem.subcontract_id == sub.id).order_by(SubcontractItem.id).with_for_update()).scalars().all()
    }
    for si in s_items:
        mi = measurement_items[si.measurement_item_id]
        if mi.settled_quantity > 0 and q4(mi.settled_quantity + si.quantity) > mi.quantity:
            raise ConflictError("Measurement item already settled", code="over_settlement")
    # check duplicate active settlement for measurement item (db unique constraint)
    existing = session.execute(
        select(SubcontractSettlementItem.id)
        .join(SubcontractSettlement, SubcontractSettlement.id == SubcontractSettlementItem.settlement_id)
        .where(
            SubcontractSettlementItem.measurement_item_id.in_(mi_ids),
            SubcontractSettlementItem.settlement_id != row.id,
            SubcontractSettlement.status.in_(("draft", "submitted", "confirmed", "rejected")),
        )
    ).first()
    if existing is not None:
        raise ConflictError("Measurement item already referenced by another settlement", code="duplicate_settlement")
    # Total settled on contract item must not exceed confirmed quantity (== effective contract qty).
    add_by_ci: dict[uuid.UUID, Decimal] = {}
    for si in s_items:
        add_by_ci[si.subcontract_item_id] = q4(add_by_ci.get(si.subcontract_item_id, ZERO) + si.quantity)
    for ci_id, add_qty in add_by_ci.items():
        ci = contract_items[ci_id]
        if q4(ci.settled_quantity + add_qty) > q4(ci.quantity):
            raise ConflictError("Settlement exceeds contract effective quantity", code="over_settlement")
    category = category_by_code(session, principal.tenant_id, "SUBCONTRACT")
    for si in s_items:
        mi = measurement_items[si.measurement_item_id]
        mi.settled_quantity = q4(mi.settled_quantity + si.quantity)
        ci = contract_items[si.subcontract_item_id]
        ci.settled_quantity = q4(ci.settled_quantity + si.quantity)
        ledger.fulfil_commitment(
            session, tenant_id=principal.tenant_id, source_domain="subcontract",
            source_id=sub.id, source_line_id=ci.id, delta_amount=si.amount,
            actor_id=principal.user_id,
        )
        ledger.post_actual(
            session, tenant_id=principal.tenant_id, project_id=project_id,
            source_domain="subcontract_settlement", source_id=row.id, source_line_id=si.id,
            source_version=1, cost_category_id=category.id, wbs_node_id=si.wbs_node_id,
            amount=si.amount, occurred_at=date.today(), actor_id=principal.user_id,
            description=f"Subcontract settlement {row.settlement_no}", currency=sub.currency,
        )
    payable = payables_service.create_payable(
        session, principal=principal, project_id=project_id,
        counterparty_id=sub.subcontractor_partner_id, currency=sub.currency,
        source_domain="subcontract_settlement", source_id=row.id,
        source_document_no=row.settlement_no, cost_category_id=category.id,
        lines=[{"source_line_id": si.id, "amount": si.amount, "description": f"{sub.subcontract_no} / settlement line {si.line_no}", "due_date": date.today()} for si in s_items],
        due_date=date.today(), description=f"分包结算 {row.settlement_no}",
    )
    row.payable_id = payable.id
    row.status = "confirmed"
    audit(session, principal, "subcontract.settled", "subcontract_settlement", row.id, {"settlement_no": row.settlement_no, "action": "confirmed", "settlement_amount": str(row.settlement_amount), "payable_id": str(payable.id)}, reason=payload.comment)
    session.flush()
    out = _settlement_out(session, row)
    session.commit()
    return out
