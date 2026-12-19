"""Labor teams, contracts, work records, measurements and settlements."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.pagination import PageParams
from app.core.tenant_dependencies import Principal
from app.modules.cost import ledger
from app.modules.labor.models import (
    LaborContract,
    LaborContractChange,
    LaborContractItem,
    LaborMeasurement,
    LaborMeasurementItem,
    LaborSettlement,
    LaborSettlementItem,
    LaborTeam,
    LaborWorkRecord,
)
from app.modules.labor.schemas import (
    ContractChangeCreate,
    ContractChangeOut,
    ContractCreate,
    ContractItemOut,
    ContractOut,
    ContractUpdate,
    MeasurementCreate,
    MeasurementItemOut,
    MeasurementOut,
    ReviewRequest,
    SettlementCreate,
    SettlementItemOut,
    SettlementOut,
    TeamCreate,
    TeamOut,
    TeamUpdate,
    WorkRecordCreate,
    WorkRecordOut,
)
from app.modules.payables import service as payables_service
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


# --- teams -----------------------------------------------------------------


def list_teams(session: Session, tenant_id: uuid.UUID, params: PageParams) -> tuple[list[TeamOut], int]:
    stmt = select(LaborTeam).where(LaborTeam.tenant_id == tenant_id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(LaborTeam.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [TeamOut.model_validate(r) for r in rows], int(total)


def create_team(session: Session, principal: Principal, payload: TeamCreate) -> TeamOut:
    no = payload.team_no or f"LT-{uuid.uuid4().hex[:10].upper()}"
    if session.execute(select(LaborTeam.id).where(LaborTeam.tenant_id == principal.tenant_id, LaborTeam.team_no == no)).scalar_one_or_none():
        raise ConflictError("Team number exists", code="team_no_exists")
    row = LaborTeam(tenant_id=principal.tenant_id, team_no=no, name=payload.name, leader_name=payload.leader_name, contact_phone=payload.contact_phone, partner_id=payload.partner_id, remark=payload.remark)
    session.add(row)
    session.flush()
    audit(session, principal, "labor.team_created", "labor_team", row.id, {"team_no": no})
    out = TeamOut.model_validate(row)
    session.commit()
    return out


def update_team(session: Session, principal: Principal, team_id: uuid.UUID, payload: TeamUpdate) -> TeamOut:
    row = session.execute(select(LaborTeam).where(LaborTeam.id == team_id, LaborTeam.tenant_id == principal.tenant_id)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Labor team not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(row, k, v)
    session.flush()
    out = TeamOut.model_validate(row)
    session.commit()
    return out


# --- contracts -------------------------------------------------------------


def _contract_out(session: Session, c: LaborContract) -> ContractOut:
    items = session.execute(select(LaborContractItem).where(LaborContractItem.labor_contract_id == c.id).order_by(LaborContractItem.line_no)).scalars().all()
    out = ContractOut.model_validate(c)
    out.items = [ContractItemOut.model_validate(i) for i in items]
    return out


def create_contract(session: Session, principal: Principal, project_id: uuid.UUID, payload: ContractCreate) -> ContractOut:
    partner = ensure_partner(session, principal.tenant_id, payload.labor_partner_id, ("labor",))
    if partner.partner_category != "labor":
        raise ValidationError("Partner must be a labor partner", code="partner_category_mismatch")
    if payload.team_id is not None:
        team = session.execute(select(LaborTeam).where(LaborTeam.id == payload.team_id, LaborTeam.tenant_id == principal.tenant_id)).scalar_one_or_none()
        if team is None:
            raise NotFoundError("Labor team not found")
    if payload.pricing_mode not in ("quantity", "daywork", "hourly"):
        raise ValidationError("Invalid pricing mode", code="invalid_pricing_mode")
    no = payload.labor_contract_no or f"LC-{uuid.uuid4().hex[:12].upper()}"
    if session.execute(select(LaborContract.id).where(LaborContract.tenant_id == principal.tenant_id, LaborContract.project_id == project_id, LaborContract.labor_contract_no == no)).scalar_one_or_none():
        raise ConflictError("Labor contract number exists", code="labor_contract_no_exists")
    total = ZERO
    items: list[LaborContractItem] = []
    for idx, item in enumerate(payload.items, start=1):
        if item.quantity <= 0 or item.unit_price < 0:
            raise ValidationError("Invalid quantity/price", code="invalid_values")
        amount = _amount(item.quantity, item.unit_price)
        total += amount
        items.append(LaborContractItem(
            tenant_id=principal.tenant_id, project_id=project_id, line_no=idx,
            item_name=item.item_name, unit=item.unit, quantity=q4(item.quantity),
            unit_price=q4(item.unit_price), amount=amount, wbs_node_id=item.wbs_node_id,
            quantity_item_id=item.quantity_item_id, task_id=item.task_id,
            confirmed_quantity=ZERO, settled_quantity=ZERO,
        ))
    contract = LaborContract(
        tenant_id=principal.tenant_id, project_id=project_id, labor_contract_no=no,
        labor_partner_id=payload.labor_partner_id, team_id=payload.team_id,
        contract_name=payload.contract_name, work_scope=payload.work_scope,
        pricing_mode=payload.pricing_mode, contract_amount=q2(total),
        start_date=payload.start_date, end_date=payload.end_date,
        payment_terms=payload.payment_terms, status="draft", created_by=principal.user_id,
    )
    session.add(contract)
    session.flush()
    for labor_item in items:
        labor_item.labor_contract_id = contract.id
        session.add(labor_item)
    session.flush()
    audit(session, principal, "labor.created", "labor_contract", contract.id, {"labor_contract_no": no, "contract_amount": str(contract.contract_amount)})
    out = _contract_out(session, contract)
    session.commit()
    return out


def list_contracts(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams, *, status_filter: str | None = None, partner_id: uuid.UUID | None = None, keyword: str | None = None) -> tuple[list[ContractOut], int]:
    stmt = select(LaborContract).where(LaborContract.tenant_id == tenant_id, LaborContract.project_id == project_id)
    if status_filter:
        stmt = stmt.where(LaborContract.status == status_filter)
    if partner_id:
        stmt = stmt.where(LaborContract.labor_partner_id == partner_id)
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(or_(LaborContract.labor_contract_no.ilike(like), LaborContract.contract_name.ilike(like)))
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(LaborContract.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [_contract_out(session, r) for r in rows], int(total)


def get_contract(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, contract_id: uuid.UUID) -> ContractOut:
    c = session.execute(select(LaborContract).where(LaborContract.id == contract_id, LaborContract.tenant_id == tenant_id, LaborContract.project_id == project_id)).scalar_one_or_none()
    if c is None:
        raise NotFoundError("Labor contract not found")
    return _contract_out(session, c)


def update_contract(session: Session, principal: Principal, project_id: uuid.UUID, contract_id: uuid.UUID, payload: ContractUpdate) -> ContractOut:
    c = session.execute(select(LaborContract).where(LaborContract.id == contract_id, LaborContract.tenant_id == principal.tenant_id, LaborContract.project_id == project_id).with_for_update()).scalar_one_or_none()
    if c is None:
        raise NotFoundError("Labor contract not found")
    if c.status != "draft":
        raise ConflictError("Only draft contracts can be edited", code="invalid_status")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(c, k, v)
    session.flush()
    out = _contract_out(session, c)
    session.commit()
    return out


def submit_contract(session: Session, principal: Principal, project_id: uuid.UUID, contract_id: uuid.UUID) -> ContractOut:
    c = session.execute(select(LaborContract).where(LaborContract.id == contract_id, LaborContract.tenant_id == principal.tenant_id, LaborContract.project_id == project_id).with_for_update()).scalar_one_or_none()
    if c is None:
        raise NotFoundError("Labor contract not found")
    if c.status != "draft":
        raise ConflictError("Only draft contracts can be submitted", code="invalid_status")
    c.status = "submitted"
    c.submitted_by = principal.user_id
    c.submitted_at = _now()
    audit(session, principal, "labor.submitted", "labor_contract", c.id, {"labor_contract_no": c.labor_contract_no})
    session.flush()
    out = _contract_out(session, c)
    session.commit()
    return out


def review_contract(session: Session, principal: Principal, project_id: uuid.UUID, contract_id: uuid.UUID, payload: ReviewRequest) -> ContractOut:
    c = session.execute(select(LaborContract).where(LaborContract.id == contract_id, LaborContract.tenant_id == principal.tenant_id, LaborContract.project_id == project_id).with_for_update()).scalar_one_or_none()
    if c is None:
        raise NotFoundError("Labor contract not found")
    if c.status != "submitted":
        raise ConflictError("Only submitted contracts can be reviewed", code="invalid_status")
    forbid_self_review(c.submitted_by, principal.user_id)
    c.reviewed_by = principal.user_id
    c.reviewed_at = _now()
    c.review_comment = payload.comment
    if payload.approve:
        c.status = "approved"
        category = category_by_code(session, principal.tenant_id, "LABOR")
        for item in session.execute(select(LaborContractItem).where(LaborContractItem.labor_contract_id == c.id)).scalars():
            ledger.post_commitment(
                session, tenant_id=principal.tenant_id, project_id=project_id,
                source_domain="labor_contract", source_id=c.id, source_line_id=item.id,
                source_version=c.change_version, cost_category_id=category.id,
                wbs_node_id=item.wbs_node_id, amount=item.amount, currency=c.currency,
                actor_id=principal.user_id, fulfilled_basis="settlement",
            )
        audit(session, principal, "labor.approved", "labor_contract", c.id, {"labor_contract_no": c.labor_contract_no, "contract_amount": str(c.contract_amount)}, reason=payload.comment)
    else:
        c.status = "rejected"
        audit(session, principal, "labor.rejected", "labor_contract", c.id, {"labor_contract_no": c.labor_contract_no}, reason=payload.comment)
    session.flush()
    out = _contract_out(session, c)
    session.commit()
    return out


def terminate_contract(session: Session, principal: Principal, project_id: uuid.UUID, contract_id: uuid.UUID) -> ContractOut:
    c = session.execute(select(LaborContract).where(LaborContract.id == contract_id, LaborContract.tenant_id == principal.tenant_id, LaborContract.project_id == project_id).with_for_update()).scalar_one_or_none()
    if c is None:
        raise NotFoundError("Labor contract not found")
    if c.status != "approved":
        raise ConflictError("Only approved contracts can be terminated", code="invalid_status")
    c.status = "terminated"
    for item in session.execute(select(LaborContractItem).where(LaborContractItem.labor_contract_id == c.id)).scalars():
        ledger.close_commitment(session, tenant_id=principal.tenant_id, source_domain="labor_contract", source_id=c.id, source_line_id=item.id, actor_id=principal.user_id, cancelled=True)
    audit(session, principal, "labor.terminated", "labor_contract", c.id, {"labor_contract_no": c.labor_contract_no})
    session.flush()
    out = _contract_out(session, c)
    session.commit()
    return out


def create_contract_change(session: Session, principal: Principal, project_id: uuid.UUID, contract_id: uuid.UUID, payload: ContractChangeCreate) -> ContractChangeOut:
    ref = session.execute(select(LaborContract).where(LaborContract.id == contract_id, LaborContract.tenant_id == principal.tenant_id, LaborContract.project_id == project_id)).scalar_one_or_none()
    if ref is None:
        raise NotFoundError("Labor contract not found")
    if ref.status not in ("draft", "submitted", "approved"):
        raise ConflictError("Contract cannot be changed", code="invalid_status")
    items = {str(i.id): i for i in session.execute(select(LaborContractItem).where(LaborContractItem.labor_contract_id == ref.id)).scalars().all()}
    before = {str(i.id): {"quantity": str(i.quantity), "unit_price": str(i.unit_price)} for i in items.values()}
    after = dict(before)
    delta = ZERO
    for c in payload.items:
        item = items.get(str(c.contract_item_id))
        if item is None:
            raise NotFoundError("Labor contract item not found")
        nq = q4(c.new_quantity if c.new_quantity is not None else item.quantity)
        np_ = q4(c.new_unit_price if c.new_unit_price is not None else item.unit_price)
        if nq <= 0 or np_ < 0:
            raise ValidationError("Invalid quantity/price", code="invalid_values")
        if nq < q4(item.confirmed_quantity):
            raise ConflictError("Changed quantity cannot be below confirmed quantity", code="quantity_below_confirmed")
        delta = q2(delta + (_amount(nq, np_) - item.amount))
        after[str(c.contract_item_id)] = {"quantity": str(nq), "unit_price": str(np_)}
    change = LaborContractChange(
        tenant_id=principal.tenant_id, project_id=project_id, labor_contract_id=ref.id,
        change_no=f"LCC-{uuid.uuid4().hex[:10].upper()}", reason=payload.reason,
        amount_delta=delta, status="draft", before_snapshot=before, after_snapshot=after,
        created_by=principal.user_id,
    )
    session.add(change)
    session.flush()
    audit(session, principal, "labor.updated", "labor_contract_change", change.id, {"change_no": change.change_no, "amount_delta": str(delta)})
    out = ContractChangeOut.model_validate(change)
    session.commit()
    return out


def list_contract_changes(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, contract_id: uuid.UUID, params: PageParams) -> tuple[list[ContractChangeOut], int]:
    ref = session.execute(select(LaborContract).where(LaborContract.id == contract_id, LaborContract.tenant_id == tenant_id, LaborContract.project_id == project_id)).scalar_one_or_none()
    if ref is None:
        raise NotFoundError("Labor contract not found")
    stmt = select(LaborContractChange).where(LaborContractChange.labor_contract_id == ref.id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(LaborContractChange.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [ContractChangeOut.model_validate(r) for r in rows], int(total)


def submit_contract_change(session: Session, principal: Principal, project_id: uuid.UUID, contract_id: uuid.UUID, change_id: uuid.UUID) -> ContractChangeOut:
    change = session.execute(select(LaborContractChange).where(LaborContractChange.id == change_id, LaborContractChange.labor_contract_id == contract_id, LaborContractChange.tenant_id == principal.tenant_id, LaborContractChange.project_id == project_id).with_for_update()).scalar_one_or_none()
    if change is None:
        raise NotFoundError("Labor contract change not found")
    if change.status != "draft":
        raise ConflictError("Only draft changes can be submitted", code="invalid_status")
    change.status = "submitted"
    change.submitted_by = principal.user_id
    change.submitted_at = _now()
    session.flush()
    out = ContractChangeOut.model_validate(change)
    session.commit()
    return out


def review_contract_change(session: Session, principal: Principal, project_id: uuid.UUID, contract_id: uuid.UUID, change_id: uuid.UUID, payload: ReviewRequest) -> ContractChangeOut:
    ref = session.execute(select(LaborContractChange).where(LaborContractChange.id == change_id, LaborContractChange.labor_contract_id == contract_id, LaborContractChange.tenant_id == principal.tenant_id, LaborContractChange.project_id == project_id)).scalar_one_or_none()
    if ref is None:
        raise NotFoundError("Labor contract change not found")
    contract = session.execute(select(LaborContract).where(LaborContract.id == ref.labor_contract_id).with_for_update()).scalar_one()
    change = session.execute(select(LaborContractChange).where(LaborContractChange.id == change_id).with_for_update()).scalar_one()
    if change.status != "submitted":
        raise ConflictError("Only submitted changes can be reviewed", code="invalid_status")
    forbid_self_review(change.submitted_by, principal.user_id)
    change.reviewed_by = principal.user_id
    change.reviewed_at = _now()
    change.review_comment = payload.comment
    if not payload.approve:
        change.status = "rejected"
        audit(session, principal, "labor.rejected", "labor_contract_change", change.id, {"change_no": change.change_no}, reason=payload.comment)
        session.flush()
        out = ContractChangeOut.model_validate(change)
        session.commit()
        return out
    items = {str(i.id): i for i in session.execute(select(LaborContractItem).where(LaborContractItem.labor_contract_id == contract.id)).scalars().all()}
    total = ZERO
    category = category_by_code(session, principal.tenant_id, "LABOR")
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
        if contract.status == "approved":
            ledger.adjust_commitment(
                session, tenant_id=principal.tenant_id, source_domain="labor_contract", source_id=contract.id,
                source_line_id=item.id, amount=item.amount, source_version=contract.change_version + 1,
                actor_id=principal.user_id, cost_category_id=category.id, wbs_node_id=item.wbs_node_id,
            )
    contract.contract_amount = total
    contract.change_version = contract.change_version + 1
    change.status = "approved"
    change.effective_at = change.reviewed_at
    audit(session, principal, "labor.approved", "labor_contract_change", change.id, {"change_no": change.change_no, "amount_delta": str(change.amount_delta), "contract_amount": str(total)}, reason=payload.comment)
    session.flush()
    out = ContractChangeOut.model_validate(change)
    session.commit()
    return out


# --- work records ----------------------------------------------------------


def create_work_record(session: Session, principal: Principal, project_id: uuid.UUID, payload: WorkRecordCreate) -> WorkRecordOut:
    contract = session.execute(select(LaborContract).where(LaborContract.id == payload.labor_contract_id, LaborContract.tenant_id == principal.tenant_id, LaborContract.project_id == project_id)).scalar_one_or_none()
    if contract is None:
        raise NotFoundError("Labor contract not found")
    if contract.status != "approved":
        raise ConflictError("Labor contract must be approved", code="contract_not_approved")
    item = session.execute(select(LaborContractItem).where(LaborContractItem.id == payload.contract_item_id, LaborContractItem.labor_contract_id == contract.id)).scalar_one_or_none()
    if item is None:
        raise NotFoundError("Labor contract item not found")
    if payload.quantity <= 0:
        raise ValidationError("Quantity must be positive", code="non_positive_quantity")
    no = payload.record_no or f"LWR-{uuid.uuid4().hex[:12].upper()}"
    if session.execute(select(LaborWorkRecord.id).where(LaborWorkRecord.tenant_id == principal.tenant_id, LaborWorkRecord.project_id == project_id, LaborWorkRecord.record_no == no)).scalar_one_or_none():
        raise ConflictError("Work record number exists", code="record_no_exists")
    row = LaborWorkRecord(
        tenant_id=principal.tenant_id, project_id=project_id, labor_contract_id=contract.id,
        contract_item_id=item.id, team_id=payload.team_id or contract.team_id, record_no=no,
        work_date=payload.work_date, quantity=q4(payload.quantity),
        unit=payload.unit or item.unit, unit_price=item.unit_price,
        description=payload.description, wbs_node_id=payload.wbs_node_id,
        quantity_item_id=payload.quantity_item_id, task_id=payload.task_id,
        evidence_document_id=payload.evidence_document_id, status="recorded",
        version=1, created_by=principal.user_id,
    )
    session.add(row)
    session.flush()
    audit(session, principal, "labor.recorded", "labor_work_record", row.id, {"record_no": no, "contract_id": str(contract.id), "quantity": str(row.quantity)})
    out = WorkRecordOut.model_validate(row)
    session.commit()
    return out


def list_work_records(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams, *, labor_contract_id: uuid.UUID | None = None, status_filter: str | None = None) -> tuple[list[WorkRecordOut], int]:
    stmt = select(LaborWorkRecord).where(LaborWorkRecord.tenant_id == tenant_id, LaborWorkRecord.project_id == project_id)
    if labor_contract_id:
        stmt = stmt.where(LaborWorkRecord.labor_contract_id == labor_contract_id)
    if status_filter:
        stmt = stmt.where(LaborWorkRecord.status == status_filter)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(LaborWorkRecord.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [WorkRecordOut.model_validate(r) for r in rows], int(total)


def get_work_record(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, record_id: uuid.UUID) -> WorkRecordOut:
    row = session.execute(select(LaborWorkRecord).where(LaborWorkRecord.id == record_id, LaborWorkRecord.tenant_id == tenant_id, LaborWorkRecord.project_id == project_id)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Labor work record not found")
    return WorkRecordOut.model_validate(row)


def submit_work_record(session: Session, principal: Principal, project_id: uuid.UUID, record_id: uuid.UUID) -> WorkRecordOut:
    row = session.execute(select(LaborWorkRecord).where(LaborWorkRecord.id == record_id, LaborWorkRecord.tenant_id == principal.tenant_id, LaborWorkRecord.project_id == project_id).with_for_update()).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Labor work record not found")
    if row.status not in ("recorded", "draft"):
        raise ConflictError("Only recorded work records can be submitted", code="invalid_status")
    row.status = "submitted"
    row.submitted_by = principal.user_id
    row.submitted_at = _now()
    audit(session, principal, "labor.recorded", "labor_work_record", row.id, {"record_no": row.record_no, "action": "submitted"})
    session.flush()
    out = WorkRecordOut.model_validate(row)
    session.commit()
    return out


def review_work_record(session: Session, principal: Principal, project_id: uuid.UUID, record_id: uuid.UUID, payload: ReviewRequest) -> WorkRecordOut:
    ref = session.execute(select(LaborWorkRecord).where(LaborWorkRecord.id == record_id, LaborWorkRecord.tenant_id == principal.tenant_id, LaborWorkRecord.project_id == project_id)).scalar_one_or_none()
    if ref is None:
        raise NotFoundError("Labor work record not found")
    session.execute(select(LaborContract).where(LaborContract.id == ref.labor_contract_id).with_for_update()).scalar_one()
    row = session.execute(select(LaborWorkRecord).where(LaborWorkRecord.id == record_id).with_for_update()).scalar_one()
    if row.status != "submitted":
        raise ConflictError("Only submitted work records can be reviewed", code="invalid_status")
    forbid_self_review(row.submitted_by, principal.user_id)
    row.reviewed_by = principal.user_id
    row.reviewed_at = _now()
    row.review_comment = payload.comment
    if not payload.approve:
        row.status = "rejected"
        audit(session, principal, "labor.rejected", "labor_work_record", row.id, {"record_no": row.record_no}, reason=payload.comment)
        session.flush()
        out = WorkRecordOut.model_validate(row)
        session.commit()
        return out
    item = session.execute(select(LaborContractItem).where(LaborContractItem.id == row.contract_item_id).with_for_update()).scalar_one()
    if q4(item.confirmed_quantity + row.quantity) > q4(item.quantity):
        raise ConflictError("Confirmed quantity exceeds contract quantity", code="over_confirmation", details={"remaining": str(q4(item.quantity - item.confirmed_quantity))})
    item.confirmed_quantity = q4(item.confirmed_quantity + row.quantity)
    row.status = "confirmed"
    audit(session, principal, "labor.confirmed", "labor_work_record", row.id, {"record_no": row.record_no, "quantity": str(row.quantity)}, reason=payload.comment)
    session.flush()
    out = WorkRecordOut.model_validate(row)
    session.commit()
    return out


def cancel_work_record(session: Session, principal: Principal, project_id: uuid.UUID, record_id: uuid.UUID) -> WorkRecordOut:
    row = session.execute(select(LaborWorkRecord).where(LaborWorkRecord.id == record_id, LaborWorkRecord.tenant_id == principal.tenant_id, LaborWorkRecord.project_id == project_id).with_for_update()).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Labor work record not found")
    if row.status not in ("recorded", "submitted"):
        raise ConflictError("Only recorded/submitted work records can be cancelled", code="invalid_status")
    row.status = "cancelled"
    audit(session, principal, "labor.updated", "labor_work_record", row.id, {"record_no": row.record_no, "action": "cancelled"})
    session.flush()
    out = WorkRecordOut.model_validate(row)
    session.commit()
    return out


# --- measurements ----------------------------------------------------------


def _measurement_out(session: Session, m: LaborMeasurement) -> MeasurementOut:
    items = session.execute(select(LaborMeasurementItem).where(LaborMeasurementItem.measurement_id == m.id).order_by(LaborMeasurementItem.line_no)).scalars().all()
    out = MeasurementOut.model_validate(m)
    out.items = [MeasurementItemOut.model_validate(i) for i in items]
    return out


def create_measurement(session: Session, principal: Principal, project_id: uuid.UUID, payload: MeasurementCreate) -> MeasurementOut:
    contract = session.execute(select(LaborContract).where(LaborContract.id == payload.labor_contract_id, LaborContract.tenant_id == principal.tenant_id, LaborContract.project_id == project_id)).scalar_one_or_none()
    if contract is None:
        raise NotFoundError("Labor contract not found")
    if contract.status != "approved":
        raise ConflictError("Labor contract must be approved", code="contract_not_approved")
    if len(set(payload.work_record_ids)) != len(payload.work_record_ids):
        raise ConflictError("Duplicate work record in measurement", code="duplicate_work_record")
    existing = session.execute(
        select(LaborMeasurementItem.id)
        .join(LaborMeasurement, LaborMeasurement.id == LaborMeasurementItem.measurement_id)
        .where(LaborMeasurementItem.tenant_id == principal.tenant_id, LaborMeasurementItem.work_record_id.in_(payload.work_record_ids), LaborMeasurement.status.in_(("draft", "submitted", "confirmed", "rejected")))
    ).first()
    if existing is not None:
        raise ConflictError("Work record already measured", code="work_record_already_measured")
    m = LaborMeasurement(
        tenant_id=principal.tenant_id, project_id=project_id, labor_contract_id=contract.id,
        measurement_no=f"LCM-{uuid.uuid4().hex[:12].upper()}", period_start=payload.period_start,
        period_end=payload.period_end, status="draft", total_amount=ZERO, created_by=principal.user_id,
    )
    session.add(m)
    session.flush()
    total = ZERO
    for idx, wr_id in enumerate(payload.work_record_ids, start=1):
        wr = session.execute(select(LaborWorkRecord).where(LaborWorkRecord.id == wr_id, LaborWorkRecord.tenant_id == principal.tenant_id, LaborWorkRecord.project_id == project_id, LaborWorkRecord.labor_contract_id == contract.id)).scalar_one_or_none()
        if wr is None:
            raise NotFoundError("Labor work record not found")
        if wr.status != "confirmed":
            raise ConflictError("Work record must be confirmed", code="work_record_not_confirmed")
        amount = _amount(wr.quantity, wr.unit_price)
        total += amount
        session.add(LaborMeasurementItem(
            tenant_id=principal.tenant_id, project_id=project_id, measurement_id=m.id,
            line_no=idx, work_record_id=wr.id, contract_item_id=wr.contract_item_id,
            quantity=wr.quantity, unit_price=wr.unit_price, amount=amount,
        ))
    m.total_amount = q2(total)
    session.flush()
    audit(session, principal, "labor.recorded", "labor_measurement", m.id, {"measurement_no": m.measurement_no, "action": "created", "total_amount": str(total)})
    out = _measurement_out(session, m)
    session.commit()
    return out


def list_measurements(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams, *, labor_contract_id: uuid.UUID | None = None, status_filter: str | None = None) -> tuple[list[MeasurementOut], int]:
    stmt = select(LaborMeasurement).where(LaborMeasurement.tenant_id == tenant_id, LaborMeasurement.project_id == project_id)
    if labor_contract_id:
        stmt = stmt.where(LaborMeasurement.labor_contract_id == labor_contract_id)
    if status_filter:
        stmt = stmt.where(LaborMeasurement.status == status_filter)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(LaborMeasurement.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [_measurement_out(session, r) for r in rows], int(total)


def get_measurement(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, measurement_id: uuid.UUID) -> MeasurementOut:
    row = session.execute(select(LaborMeasurement).where(LaborMeasurement.id == measurement_id, LaborMeasurement.tenant_id == tenant_id, LaborMeasurement.project_id == project_id)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Labor measurement not found")
    return _measurement_out(session, row)


def submit_measurement(session: Session, principal: Principal, project_id: uuid.UUID, measurement_id: uuid.UUID) -> MeasurementOut:
    row = session.execute(select(LaborMeasurement).where(LaborMeasurement.id == measurement_id, LaborMeasurement.tenant_id == principal.tenant_id, LaborMeasurement.project_id == project_id).with_for_update()).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Labor measurement not found")
    if row.status != "draft":
        raise ConflictError("Only draft measurements can be submitted", code="invalid_status")
    row.status = "submitted"
    row.submitted_by = principal.user_id
    row.submitted_at = _now()
    session.flush()
    out = _measurement_out(session, row)
    session.commit()
    return out


def review_measurement(session: Session, principal: Principal, project_id: uuid.UUID, measurement_id: uuid.UUID, payload: ReviewRequest) -> MeasurementOut:
    row = session.execute(select(LaborMeasurement).where(LaborMeasurement.id == measurement_id, LaborMeasurement.tenant_id == principal.tenant_id, LaborMeasurement.project_id == project_id).with_for_update()).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Labor measurement not found")
    if row.status != "submitted":
        raise ConflictError("Only submitted measurements can be reviewed", code="invalid_status")
    forbid_self_review(row.submitted_by, principal.user_id)
    row.reviewed_by = principal.user_id
    row.reviewed_at = _now()
    row.review_comment = payload.comment
    if payload.approve:
        row.status = "confirmed"
        audit(session, principal, "labor.confirmed", "labor_measurement", row.id, {"measurement_no": row.measurement_no, "action": "confirmed"}, reason=payload.comment)
    else:
        row.status = "rejected"
        audit(session, principal, "labor.rejected", "labor_measurement", row.id, {"measurement_no": row.measurement_no}, reason=payload.comment)
    session.flush()
    out = _measurement_out(session, row)
    session.commit()
    return out


# --- settlements -----------------------------------------------------------


def _settlement_out(session: Session, s: LaborSettlement) -> SettlementOut:
    items = session.execute(select(LaborSettlementItem).where(LaborSettlementItem.settlement_id == s.id).order_by(LaborSettlementItem.line_no)).scalars().all()
    out = SettlementOut.model_validate(s)
    out.items = [SettlementItemOut.model_validate(i) for i in items]
    return out


def create_settlement(session: Session, principal: Principal, project_id: uuid.UUID, payload: SettlementCreate) -> SettlementOut:
    contract = session.execute(select(LaborContract).where(LaborContract.id == payload.labor_contract_id, LaborContract.tenant_id == principal.tenant_id, LaborContract.project_id == project_id)).scalar_one_or_none()
    if contract is None:
        raise NotFoundError("Labor contract not found")
    if contract.status != "approved":
        raise ConflictError("Labor contract must be approved", code="contract_not_approved")
    settlement = LaborSettlement(
        tenant_id=principal.tenant_id, project_id=project_id, labor_contract_id=contract.id,
        settlement_no=f"LCS-{uuid.uuid4().hex[:12].upper()}", status="draft",
        settlement_amount=ZERO, reason=payload.reason, created_by=principal.user_id,
    )
    session.add(settlement)
    session.flush()
    total = ZERO
    seen: set[tuple[str, uuid.UUID]] = set()
    for idx, line in enumerate(payload.items, start=1):
        key = (line.source_kind, line.source_id)
        if key in seen:
            raise ConflictError("Duplicate source in settlement", code="duplicate_settlement_item")
        seen.add(key)
        if line.source_kind == "work_record":
            wr = session.execute(select(LaborWorkRecord).where(LaborWorkRecord.id == line.source_id, LaborWorkRecord.tenant_id == principal.tenant_id, LaborWorkRecord.project_id == project_id, LaborWorkRecord.labor_contract_id == contract.id)).scalar_one_or_none()
            if wr is None:
                raise NotFoundError("Labor work record not found")
            if wr.status != "confirmed":
                raise ConflictError("Work record must be confirmed", code="work_record_not_confirmed")
            existing_settle = session.execute(select(LaborSettlementItem.id).where(LaborSettlementItem.tenant_id == principal.tenant_id, LaborSettlementItem.source_kind == "work_record", LaborSettlementItem.source_id == wr.id)).scalar_one_or_none()
            if existing_settle is not None:
                raise ConflictError("Work record already settled", code="duplicate_settlement")
            if q4(line.quantity) != q4(wr.quantity):
                raise ValidationError("Settlement quantity must equal confirmed work record quantity", code="quantity_mismatch")
            ci = session.execute(select(LaborContractItem).where(LaborContractItem.id == wr.contract_item_id)).scalar_one()
            amount = _amount(line.quantity, wr.unit_price)
            settlement_item = LaborSettlementItem(
                tenant_id=principal.tenant_id, project_id=project_id, settlement_id=settlement.id,
                line_no=idx, contract_item_id=ci.id, source_kind="work_record", source_id=wr.id,
                quantity=q4(line.quantity), unit_price=wr.unit_price, amount=amount,
            )
        elif line.source_kind == "measurement_item":
            mi = session.execute(
                select(LaborMeasurementItem)
                .join(LaborMeasurement, LaborMeasurement.id == LaborMeasurementItem.measurement_id)
                .where(LaborMeasurementItem.id == line.source_id, LaborMeasurementItem.tenant_id == principal.tenant_id, LaborMeasurementItem.project_id == project_id, LaborMeasurement.labor_contract_id == contract.id, LaborMeasurement.status == "confirmed")
            ).scalar_one_or_none()
            if mi is None:
                raise NotFoundError("Confirmed measurement item not found")
            existing_settle = session.execute(select(LaborSettlementItem.id).where(LaborSettlementItem.tenant_id == principal.tenant_id, LaborSettlementItem.source_kind == "measurement_item", LaborSettlementItem.source_id == mi.id)).scalar_one_or_none()
            if existing_settle is not None:
                raise ConflictError("Measurement item already settled", code="duplicate_settlement")
            if q4(line.quantity) != q4(mi.quantity):
                raise ValidationError("Settlement quantity must equal measurement quantity", code="quantity_mismatch")
            ci = session.execute(select(LaborContractItem).where(LaborContractItem.id == mi.contract_item_id)).scalar_one()
            amount = _amount(line.quantity, mi.unit_price)
            settlement_item = LaborSettlementItem(
                tenant_id=principal.tenant_id, project_id=project_id, settlement_id=settlement.id,
                line_no=idx, contract_item_id=ci.id, source_kind="measurement_item", source_id=mi.id,
                quantity=q4(line.quantity), unit_price=mi.unit_price, amount=amount,
            )
        else:
            raise ValidationError("Invalid source_kind", code="invalid_source_kind")
        total += amount
        session.add(settlement_item)
    settlement.settlement_amount = q2(total)
    session.flush()
    audit(session, principal, "labor.settled", "labor_settlement", settlement.id, {"settlement_no": settlement.settlement_no, "settlement_amount": str(total), "action": "created"})
    out = _settlement_out(session, settlement)
    session.commit()
    return out


def list_settlements(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams, *, labor_contract_id: uuid.UUID | None = None, status_filter: str | None = None) -> tuple[list[SettlementOut], int]:
    stmt = select(LaborSettlement).where(LaborSettlement.tenant_id == tenant_id, LaborSettlement.project_id == project_id)
    if labor_contract_id:
        stmt = stmt.where(LaborSettlement.labor_contract_id == labor_contract_id)
    if status_filter:
        stmt = stmt.where(LaborSettlement.status == status_filter)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(LaborSettlement.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [_settlement_out(session, r) for r in rows], int(total)


def get_settlement(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, settlement_id: uuid.UUID) -> SettlementOut:
    row = session.execute(select(LaborSettlement).where(LaborSettlement.id == settlement_id, LaborSettlement.tenant_id == tenant_id, LaborSettlement.project_id == project_id)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Labor settlement not found")
    return _settlement_out(session, row)


def submit_settlement(session: Session, principal: Principal, project_id: uuid.UUID, settlement_id: uuid.UUID) -> SettlementOut:
    row = session.execute(select(LaborSettlement).where(LaborSettlement.id == settlement_id, LaborSettlement.tenant_id == principal.tenant_id, LaborSettlement.project_id == project_id).with_for_update()).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Labor settlement not found")
    if row.status != "draft":
        raise ConflictError("Only draft settlements can be submitted", code="invalid_status")
    row.status = "submitted"
    row.submitted_by = principal.user_id
    row.submitted_at = _now()
    session.flush()
    out = _settlement_out(session, row)
    session.commit()
    return out


def confirm_settlement(session: Session, principal: Principal, project_id: uuid.UUID, settlement_id: uuid.UUID, payload: ReviewRequest) -> SettlementOut:
    ref = session.execute(select(LaborSettlement).where(LaborSettlement.id == settlement_id, LaborSettlement.tenant_id == principal.tenant_id, LaborSettlement.project_id == project_id)).scalar_one_or_none()
    if ref is None:
        raise NotFoundError("Labor settlement not found")
    contract = session.execute(select(LaborContract).where(LaborContract.id == ref.labor_contract_id).with_for_update()).scalar_one()
    row = session.execute(select(LaborSettlement).where(LaborSettlement.id == settlement_id).with_for_update()).scalar_one()
    if row.status != "submitted":
        raise ConflictError("Only submitted settlements can be reviewed", code="invalid_status")
    forbid_self_review(row.submitted_by, principal.user_id)
    row.reviewed_by = principal.user_id
    row.reviewed_at = _now()
    row.review_comment = payload.comment
    if not payload.approve:
        row.status = "rejected"
        audit(session, principal, "labor.rejected", "labor_settlement", row.id, {"settlement_no": row.settlement_no}, reason=payload.comment)
        session.flush()
        out = _settlement_out(session, row)
        session.commit()
        return out
    s_items = session.execute(select(LaborSettlementItem).where(LaborSettlementItem.settlement_id == row.id).order_by(LaborSettlementItem.line_no)).scalars().all()
    contract_items = {
        ci.id: ci for ci in session.execute(select(LaborContractItem).where(LaborContractItem.labor_contract_id == contract.id).order_by(LaborContractItem.id).with_for_update()).scalars().all()
    }
    add_by_item: dict[uuid.UUID, Decimal] = {}
    for si in s_items:
        add_by_item[si.contract_item_id] = q4(add_by_item.get(si.contract_item_id, ZERO) + si.quantity)
    for ci_id, add_qty in add_by_item.items():
        ci = contract_items[ci_id]
        if q4(ci.settled_quantity + add_qty) > q4(ci.quantity):
            raise ConflictError("Settlement exceeds contract quantity", code="over_settlement")
        if q4(ci.settled_quantity + add_qty) > q4(ci.confirmed_quantity):
            raise ConflictError("Settlement exceeds confirmed quantity", code="over_settlement")
    category = category_by_code(session, principal.tenant_id, "LABOR")
    for si in s_items:
        ci = contract_items[si.contract_item_id]
        ci.settled_quantity = q4(ci.settled_quantity + si.quantity)
        ledger.fulfil_commitment(
            session, tenant_id=principal.tenant_id, source_domain="labor_contract",
            source_id=contract.id, source_line_id=ci.id, delta_amount=si.amount,
            actor_id=principal.user_id,
        )
        ledger.post_actual(
            session, tenant_id=principal.tenant_id, project_id=project_id,
            source_domain="labor_settlement", source_id=row.id, source_line_id=si.id,
            source_version=1, cost_category_id=category.id, wbs_node_id=ci.wbs_node_id,
            amount=si.amount, occurred_at=date.today(), actor_id=principal.user_id,
            description=f"Labor settlement {row.settlement_no}", currency=contract.currency,
        )
    payable = payables_service.create_payable(
        session, principal=principal, project_id=project_id,
        counterparty_id=contract.labor_partner_id, currency=contract.currency,
        source_domain="labor_settlement", source_id=row.id,
        source_document_no=row.settlement_no, cost_category_id=category.id,
        lines=[{"source_line_id": si.id, "amount": si.amount, "description": f"{contract.labor_contract_no} / settlement line {si.line_no}", "due_date": date.today()} for si in s_items],
        due_date=date.today(), description=f"劳务结算 {row.settlement_no}",
    )
    row.payable_id = payable.id
    row.status = "confirmed"
    audit(session, principal, "labor.settled", "labor_settlement", row.id, {"settlement_no": row.settlement_no, "action": "confirmed", "settlement_amount": str(row.settlement_amount), "payable_id": str(payable.id)}, reason=payload.comment)
    session.flush()
    out = _settlement_out(session, row)
    session.commit()
    return out
