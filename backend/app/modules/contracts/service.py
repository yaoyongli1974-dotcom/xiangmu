"""Contract, contract change, payment plan and receipt business services."""

from __future__ import annotations

import hashlib
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.pagination import PageParams, pagination_params  # noqa: F401
from app.core.tenant_dependencies import Principal, bind_tenant_tx
from app.modules.audit.service import record_audit
from app.modules.contracts.access import (
    accessible_project_ids,
    ensure_project_visible,
)
from app.modules.contracts.models import (
    Contract,
    ContractChange,
    ContractVersion,
    PaymentPlan,
    PaymentReceipt,
)
from app.modules.contracts.schemas import (
    ContractChangeCreate,
    ContractChangeOut,
    ContractCreate,
    ContractOut,
    ContractPaymentSummary,
    ContractReview,
    ContractUpdate,
    ContractVersionOut,
    PaymentPlanCreate,
    PaymentPlanOut,
    PaymentPlanUpdate,
    PaymentReceiptCreate,
    PaymentReceiptOut,
)
from app.modules.project.models import Project

ZERO = Decimal("0.00")


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"))


# Canonicalisation markers for the idempotency request fingerprint. They are
# single control pictures that cannot appear in validated business text, so the
# joined payload is unambiguous. ``tenant_id`` is intentionally excluded: the
# lookup is already scoped per tenant (uq_payment_receipts_idem) and the
# fingerprint is never persisted outside its own tenant row.
_FINGERPRINT_SEP = "\u241f"
_FINGERPRINT_NULL = "\u2400"


def _canonical(value: object) -> str:
    if value is None:
        return _FINGERPRINT_NULL
    if isinstance(value, Decimal):
        return str(_money(value))
    return str(value)


def _receipt_fingerprint(
    *,
    contract_id: uuid.UUID,
    payment_plan_id: uuid.UUID | None,
    receipt_no: str,
    received_amount: Decimal,
    received_at: date,
    payment_method: str,
    reference_no: str | None,
    description: str | None,
) -> str:
    """SHA-256 over the canonical receipt business payload.

    Decimal amounts are quantized before hashing (never float), dates/UUIDs use
    their canonical ISO text and NULLs use a reserved marker, so two requests
    that mean the same business operation always hash identically.
    """
    canonical = _FINGERPRINT_SEP.join(
        _canonical(value)
        for value in (
            contract_id,
            payment_plan_id,
            receipt_no,
            received_amount,
            received_at,
            payment_method,
            reference_no,
            description,
        )
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _fingerprint_conflict_details(
    *,
    existing: PaymentReceipt,
    payment_plan_id: uuid.UUID | None,
    receipt_no: str,
    amount: Decimal,
    received_at: date,
    payment_method: str,
    reference_no: str | None,
    description: str | None,
) -> dict[str, Any]:
    """Which business fields differ for the same idempotency key.

    The stored record's values are deliberately not echoed: only the field names
    are reported so a replayed key cannot be used to probe another record.
    """
    mismatched_fields = [
        name
        for name, current, stored in (
            ("payment_plan_id", payment_plan_id, existing.payment_plan_id),
            ("receipt_no", receipt_no, existing.receipt_no),
            ("received_amount", _money(amount), _money(existing.received_amount)),
            ("received_at", received_at, existing.received_at),
            ("payment_method", payment_method, existing.payment_method),
            ("reference_no", reference_no, existing.reference_no),
            ("description", description, existing.description),
        )
        if current != stored
    ]
    return {
        "reason": (
            "request_fingerprint_mismatch"
            if existing.request_fingerprint is not None
            else "legacy_record_field_mismatch"
        ),
        "mismatched_fields": mismatched_fields or ["request_payload"],
        "stored_status": existing.status,
    }


def _idempotent_replay_matches(
    existing: PaymentReceipt,
    *,
    contract_id: uuid.UUID,
    fingerprint: str,
    payload: PaymentReceiptCreate,
    amount: Decimal,
) -> bool:
    if existing.contract_id != contract_id:
        return False
    if existing.request_fingerprint is not None:
        return existing.request_fingerprint == fingerprint
    # Legacy pre-v0.9.1 row without a stored fingerprint: fall back to a strict
    # field-by-field comparison of the canonical business payload.
    return (
        existing.payment_plan_id == payload.payment_plan_id
        and existing.receipt_no == payload.receipt_no
        and _money(existing.received_amount) == _money(amount)
        and existing.received_at == payload.received_at
        and existing.payment_method == payload.payment_method
        and existing.reference_no == payload.reference_no
        and existing.description == payload.description
    )


def _find_receipt_by_idempotency_key(
    session: Session, tenant_id: uuid.UUID, idempotency_key: str
) -> PaymentReceipt | None:
    """Read the record that already owns this idempotency key.

    Deliberately a plain (non-locking) read: the duplicate-insert race is settled
    by ``uq_payment_receipts_idem`` plus the contract row lock, and locking here
    would invert the lock order used by ``reverse_receipt`` (receipt -> contract).
    """
    return session.execute(
        select(PaymentReceipt).where(
            PaymentReceipt.tenant_id == tenant_id,
            PaymentReceipt.idempotency_key == idempotency_key,
        )
    ).scalar_one_or_none()


def _resolve_idempotent_replay(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    idempotency_key: str,
    contract_id: uuid.UUID,
    fingerprint: str,
    payload: PaymentReceiptCreate,
    amount: Decimal,
) -> PaymentReceiptOut | None:
    """Return the original receipt for a matching replay, else raise 409."""
    existing = _find_receipt_by_idempotency_key(session, tenant_id, idempotency_key)
    if existing is None:
        return None
    if _idempotent_replay_matches(
        existing,
        contract_id=contract_id,
        fingerprint=fingerprint,
        payload=payload,
        amount=amount,
    ):
        return PaymentReceiptOut.model_validate(existing)
    raise _idempotency_conflict(
        existing=existing,
        contract_id=contract_id,
        payment_plan_id=payload.payment_plan_id,
        receipt_no=payload.receipt_no,
        amount=amount,
        received_at=payload.received_at,
        payment_method=payload.payment_method,
        reference_no=payload.reference_no,
        description=payload.description,
    )


def _idempotency_conflict(
    *,
    existing: PaymentReceipt,
    contract_id: uuid.UUID,
    payment_plan_id: uuid.UUID | None,
    receipt_no: str,
    amount: Decimal,
    received_at: date,
    payment_method: str,
    reference_no: str | None,
    description: str | None,
) -> ConflictError:
    details = _fingerprint_conflict_details(
        existing=existing,
        payment_plan_id=payment_plan_id,
        receipt_no=receipt_no,
        amount=amount,
        received_at=received_at,
        payment_method=payment_method,
        reference_no=reference_no,
        description=description,
    )
    if existing.contract_id != contract_id:
        details["mismatched_fields"].insert(0, "contract_id")
    return ConflictError(
        "Idempotency key was already used for a different receipt request",
        code="idempotency_key_conflict",
        details=details,
    )


def _snapshot(contract: Contract) -> dict[str, Any]:
    return {
        "contract_no": contract.contract_no,
        "contract_name": contract.contract_name,
        "contract_type": contract.contract_type,
        "counterparty_name": contract.counterparty_name,
        "counterparty_type": contract.counterparty_type,
        "signed_at": contract.signed_at.isoformat() if contract.signed_at else None,
        "effective_at": contract.effective_at.isoformat() if contract.effective_at else None,
        "expired_at": contract.expired_at.isoformat() if contract.expired_at else None,
        "original_amount": str(contract.original_amount),
        "current_amount": str(contract.current_amount),
        "currency": contract.currency,
        "status": contract.status,
        "description": contract.description,
    }


def _add_version(
    session: Session,
    contract: Contract,
    *,
    summary: str,
    actor_user_id: uuid.UUID | None,
) -> ContractVersion:
    max_no = session.execute(
        select(func.coalesce(func.max(ContractVersion.version_no), 0)).where(
            ContractVersion.tenant_id == contract.tenant_id,
            ContractVersion.contract_id == contract.id,
        )
    ).scalar_one()
    version = ContractVersion(
        tenant_id=contract.tenant_id,
        contract_id=contract.id,
        version_no=int(max_no) + 1,
        change_summary=summary,
        snapshot=_snapshot(contract),
        created_by=actor_user_id,
    )
    session.add(version)
    return version


def _active_receipt_total(
    session: Session, contract_id: uuid.UUID, tenant_id: uuid.UUID
) -> Decimal:
    total = session.execute(
        select(func.coalesce(func.sum(PaymentReceipt.received_amount), 0)).where(
            PaymentReceipt.tenant_id == tenant_id,
            PaymentReceipt.contract_id == contract_id,
            PaymentReceipt.status == "active",
        )
    ).scalar_one()
    return _money(Decimal(total))


def _planned_total(
    session: Session,
    contract_id: uuid.UUID,
    tenant_id: uuid.UUID,
    *,
    exclude: uuid.UUID | None = None,
) -> Decimal:
    stmt = select(func.coalesce(func.sum(PaymentPlan.planned_amount), 0)).where(
        PaymentPlan.tenant_id == tenant_id,
        PaymentPlan.contract_id == contract_id,
        PaymentPlan.status != "cancelled",
    )
    if exclude is not None:
        stmt = stmt.where(PaymentPlan.id != exclude)
    return _money(Decimal(session.execute(stmt).scalar_one()))


def _contract_out(contract: Contract, received: Decimal) -> ContractOut:
    out = ContractOut.model_validate(contract)
    out.change_amount = _money(contract.current_amount - contract.original_amount)
    out.received_amount = received
    out.outstanding_amount = _money(contract.current_amount - received)
    return out


def _get_contract(session: Session, tenant_id: uuid.UUID, contract_id: uuid.UUID) -> Contract:
    contract = session.execute(
        select(Contract).where(Contract.id == contract_id, Contract.tenant_id == tenant_id)
    ).scalar_one_or_none()
    if contract is None:
        raise NotFoundError("Contract not found")
    return contract


def _get_contract_locked(
    session: Session, tenant_id: uuid.UUID, contract_id: uuid.UUID
) -> Contract:
    """Load a contract with a row lock for amount-affecting writes.

    Canonical lock order (v0.10.0): ``contracts`` -> ``contract_changes`` /
    ``payment_plans`` -> ``payment_receipts``. Every amount-affecting write
    resolves the parent from an unlocked read, locks the contract first, and
    only then locks the child row (and re-checks its state).
    """
    contract = session.execute(
        select(Contract)
        .where(Contract.id == contract_id, Contract.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if contract is None:
        raise NotFoundError("Contract not found")
    return contract


def _lock_change_in_contract_order(
    session: Session, principal: Principal, change_id: uuid.UUID
) -> tuple[Contract, ContractChange]:
    """Lock a contract change using the canonical contract -> child order.

    Independent reads resolve the parent first so the contract row is always the
    first lock held by any amount-affecting write in this module.
    """
    contract_id = session.execute(
        select(ContractChange.contract_id).where(
            ContractChange.id == change_id,
            ContractChange.tenant_id == principal.tenant_id,
        )
    ).scalar_one_or_none()
    if contract_id is None:
        raise NotFoundError("Contract change not found")
    contract = _get_contract_locked(session, principal.tenant_id, contract_id)
    change = session.execute(
        select(ContractChange)
        .where(
            ContractChange.id == change_id,
            ContractChange.tenant_id == principal.tenant_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if change is None:
        raise NotFoundError("Contract change not found")
    return contract, change


def _contract_out_with_totals(session: Session, contract: Contract) -> ContractOut:
    return _contract_out(contract, _active_receipt_total(session, contract.id, contract.tenant_id))


def list_contracts(
    session: Session,
    principal: Principal,
    params: PageParams,
    *,
    project_id: uuid.UUID | None = None,
    status_filter: str | None = None,
    keyword: str | None = None,
) -> tuple[list[ContractOut], int]:
    ids = accessible_project_ids(session, principal, "contract.read")
    conditions = [Contract.tenant_id == principal.tenant_id]
    if ids is not None:
        conditions.append(Contract.project_id.in_(ids))
    if project_id is not None:
        if ids is not None and project_id not in ids:
            return [], 0
        conditions.append(Contract.project_id == project_id)
    if status_filter:
        conditions.append(Contract.status == status_filter)
    if keyword:
        escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        conditions.append(
            or_(
                Contract.contract_name.ilike(f"%{escaped}%", escape="\\"),
                Contract.contract_no.ilike(f"%{escaped}%", escape="\\"),
                Contract.counterparty_name.ilike(f"%{escaped}%", escape="\\"),
            )
        )
    total = session.execute(
        select(func.count()).select_from(Contract).where(*conditions)
    ).scalar_one()
    contracts = (
        session.execute(
            select(Contract)
            .where(*conditions)
            .order_by(Contract.created_at.desc(), Contract.id.desc())
            .offset(params.offset)
            .limit(params.limit)
        )
        .scalars()
        .all()
    )
    contract_ids = [c.id for c in contracts]
    received_map: dict[uuid.UUID, Decimal] = {}
    if contract_ids:
        rows = session.execute(
            select(
                PaymentReceipt.contract_id,
                func.coalesce(func.sum(PaymentReceipt.received_amount), 0),
            )
            .where(
                PaymentReceipt.tenant_id == principal.tenant_id,
                PaymentReceipt.contract_id.in_(contract_ids),
                PaymentReceipt.status == "active",
            )
            .group_by(PaymentReceipt.contract_id)
        ).all()
        received_map = {row[0]: _money(Decimal(row[1])) for row in rows}
    return [_contract_out(c, received_map.get(c.id, ZERO)) for c in contracts], int(total)


def list_project_contracts(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    params: PageParams,
    *,
    status_filter: str | None = None,
) -> tuple[list[ContractOut], int]:
    conditions = [Contract.tenant_id == tenant_id, Contract.project_id == project_id]
    if status_filter:
        conditions.append(Contract.status == status_filter)
    total = session.execute(
        select(func.count()).select_from(Contract).where(*conditions)
    ).scalar_one()
    contracts = (
        session.execute(
            select(Contract)
            .where(*conditions)
            .order_by(Contract.created_at.desc(), Contract.id.desc())
            .offset(params.offset)
            .limit(params.limit)
        )
        .scalars()
        .all()
    )
    result = []
    for contract in contracts:
        result.append(_contract_out_with_totals(session, contract))
    return result, int(total)


def get_contract(session: Session, principal: Principal, contract_id: uuid.UUID) -> ContractOut:
    contract = _get_contract(session, principal.tenant_id, contract_id)
    ensure_project_visible(session, principal, contract.project_id, permission="contract.read")
    return _contract_out_with_totals(session, contract)


def create_contract(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: ContractCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ContractOut:
    project = session.execute(
        select(Project).where(
            Project.id == project_id,
            Project.tenant_id == tenant_id,
            Project.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if project is None:
        raise NotFoundError("Project not found")
    existing = session.execute(
        select(Contract.id).where(
            Contract.tenant_id == tenant_id,
            Contract.project_id == project_id,
            Contract.contract_no == payload.contract_no,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError("Contract number already exists", code="contract_no_exists")
    amount = _money(payload.original_amount)
    contract = Contract(
        tenant_id=tenant_id,
        project_id=project_id,
        contract_no=payload.contract_no,
        contract_name=payload.contract_name,
        contract_type=payload.contract_type,
        counterparty_name=payload.counterparty_name,
        counterparty_type=payload.counterparty_type,
        signed_at=payload.signed_at,
        effective_at=payload.effective_at,
        expired_at=payload.expired_at,
        original_amount=amount,
        current_amount=amount,
        currency=payload.currency.upper(),
        status="draft",
        description=payload.description,
        created_by=actor_user_id,
    )
    session.add(contract)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError("Contract number already exists", code="contract_no_exists") from exc
    record_audit(
        session,
        tenant_id=tenant_id,
        action="contract.created",
        resource_type="contract",
        resource_id=contract.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "project_id": str(project_id),
            "contract_no": contract.contract_no,
            "original_amount": str(amount),
        },
    )
    out = _contract_out(contract, ZERO)
    session.commit()
    return out


def update_contract(
    session: Session,
    principal: Principal,
    contract_id: uuid.UUID,
    payload: ContractUpdate,
) -> ContractOut:
    contract = session.execute(
        select(Contract)
        .where(Contract.id == contract_id, Contract.tenant_id == principal.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if contract is None:
        raise NotFoundError("Contract not found")
    ensure_project_visible(session, principal, contract.project_id, permission="contract.manage")
    if contract.status != "draft":
        raise ConflictError("Only draft contracts can be edited", code="contract_not_editable")
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        if field == "original_amount" and value is not None:
            value = _money(value)
        if field == "currency" and value is not None:
            value = value.upper()
        if field in {"signed_at", "effective_at", "expired_at"} and value is None:
            continue
        setattr(contract, field, value)
    if payload.original_amount is not None:
        contract.current_amount = _money(payload.original_amount)
    if (
        contract.effective_at
        and contract.expired_at
        and contract.effective_at > contract.expired_at
    ):
        raise ValidationError("effective_at must not be after expired_at")
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="contract.updated",
        resource_type="contract",
        resource_id=contract.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={"project_id": str(contract.project_id), "fields": sorted(changes.keys())},
    )
    session.flush()
    out = _contract_out_with_totals(session, contract)
    session.commit()
    return out


def submit_contract(
    session: Session,
    principal: Principal,
    contract_id: uuid.UUID,
) -> ContractOut:
    contract = session.execute(
        select(Contract)
        .where(Contract.id == contract_id, Contract.tenant_id == principal.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if contract is None:
        raise NotFoundError("Contract not found")
    ensure_project_visible(session, principal, contract.project_id, permission="contract.manage")
    if contract.status != "draft":
        raise ConflictError("Only draft contracts can be submitted", code="invalid_state")
    contract.status = "submitted"
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="contract.submitted",
        resource_type="contract",
        resource_id=contract.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={"project_id": str(contract.project_id)},
    )
    session.flush()
    out = _contract_out_with_totals(session, contract)
    session.commit()
    return out


def review_contract(
    session: Session,
    principal: Principal,
    contract_id: uuid.UUID,
    payload: ContractReview,
) -> ContractOut:
    contract = session.execute(
        select(Contract)
        .where(Contract.id == contract_id, Contract.tenant_id == principal.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if contract is None:
        raise NotFoundError("Contract not found")
    ensure_project_visible(session, principal, contract.project_id, permission="contract.review")
    if contract.status != "submitted":
        raise ConflictError("Contract is not awaiting review", code="invalid_state")
    contract.status = "active" if payload.approve else "rejected"
    if payload.approve:
        _add_version(
            session,
            contract,
            summary="contract activated",
            actor_user_id=principal.user_id,
        )
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="contract.reviewed",
        resource_type="contract",
        resource_id=contract.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        result="success" if payload.approve else "rejected",
        reason=payload.comment,
        metadata={
            "project_id": str(contract.project_id),
            "approve": payload.approve,
            "status": contract.status,
        },
    )
    session.flush()
    out = _contract_out_with_totals(session, contract)
    session.commit()
    return out


def list_contract_versions(
    session: Session, principal: Principal, contract_id: uuid.UUID
) -> list[ContractVersionOut]:
    contract = _get_contract(session, principal.tenant_id, contract_id)
    ensure_project_visible(session, principal, contract.project_id, permission="contract.read")
    versions = (
        session.execute(
            select(ContractVersion)
            .where(
                ContractVersion.tenant_id == principal.tenant_id,
                ContractVersion.contract_id == contract_id,
            )
            .order_by(ContractVersion.version_no.desc())
        )
        .scalars()
        .all()
    )
    return [ContractVersionOut.model_validate(v) for v in versions]


def list_contract_changes(
    session: Session, principal: Principal, contract_id: uuid.UUID
) -> list[ContractChangeOut]:
    contract = _get_contract(session, principal.tenant_id, contract_id)
    ensure_project_visible(session, principal, contract.project_id, permission="contract.read")
    changes = (
        session.execute(
            select(ContractChange)
            .where(
                ContractChange.tenant_id == principal.tenant_id,
                ContractChange.contract_id == contract_id,
            )
            .order_by(ContractChange.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [ContractChangeOut.model_validate(c) for c in changes]


def list_global_changes(
    session: Session,
    principal: Principal,
    params: PageParams,
    *,
    status_filter: str | None = None,
) -> tuple[list[ContractChangeOut], int]:
    ids = accessible_project_ids(session, principal, "contract.read")
    conditions = [ContractChange.tenant_id == principal.tenant_id]
    if ids is not None:
        conditions.append(Contract.project_id.in_(ids))
    if status_filter:
        conditions.append(ContractChange.status == status_filter)
    base = (
        select(ContractChange, Contract.project_id)
        .join(Contract, Contract.id == ContractChange.contract_id)
        .where(*conditions)
    )
    count_stmt = select(func.count()).select_from(
        select(ContractChange.id)
        .join(Contract, Contract.id == ContractChange.contract_id)
        .where(*conditions)
        .subquery()
    )
    total = session.execute(count_stmt).scalar_one()
    rows = session.execute(
        base.order_by(ContractChange.created_at.desc(), ContractChange.id.desc())
        .offset(params.offset)
        .limit(params.limit)
    ).all()
    items: list[ContractChangeOut] = []
    for change, _project_id in rows:
        items.append(ContractChangeOut.model_validate(change))
    return items, int(total)


def create_contract_change(
    session: Session,
    principal: Principal,
    contract_id: uuid.UUID,
    payload: ContractChangeCreate,
) -> ContractChangeOut:
    contract = session.execute(
        select(Contract)
        .where(Contract.id == contract_id, Contract.tenant_id == principal.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if contract is None:
        raise NotFoundError("Contract not found")
    ensure_project_visible(session, principal, contract.project_id, permission="contract.manage")
    if contract.status != "active":
        raise ConflictError("Only active contracts can be changed", code="invalid_contract_state")
    delta = _money(payload.amount_delta)
    proposed = _money(contract.current_amount + delta)
    if proposed < ZERO:
        raise ValidationError(
            "proposed_amount must not be negative", code="negative_proposed_amount"
        )
    change_no = payload.change_no
    if not change_no:
        count = session.execute(
            select(func.count())
            .select_from(ContractChange)
            .where(
                ContractChange.tenant_id == principal.tenant_id,
                ContractChange.contract_id == contract.id,
            )
        ).scalar_one()
        change_no = f"CHG-{int(count) + 1:04d}"
    exists = session.execute(
        select(ContractChange.id).where(
            ContractChange.tenant_id == principal.tenant_id,
            ContractChange.contract_id == contract.id,
            ContractChange.change_no == change_no,
        )
    ).scalar_one_or_none()
    if exists is not None:
        raise ConflictError("Change number already exists", code="change_no_exists")
    change = ContractChange(
        tenant_id=principal.tenant_id,
        contract_id=contract.id,
        change_no=change_no,
        change_type=payload.change_type,
        change_reason=payload.change_reason,
        amount_delta=delta,
        proposed_amount=proposed,
        status="draft",
        created_by=principal.user_id,
    )
    session.add(change)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError("Change number already exists", code="change_no_exists") from exc
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="contract_change.created",
        resource_type="contract_change",
        resource_id=change.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={
            "project_id": str(contract.project_id),
            "contract_id": str(contract.id),
            "change_no": change.change_no,
            "amount_delta": str(delta),
        },
    )
    session.flush()
    out = ContractChangeOut.model_validate(change)
    session.commit()
    return out


def update_contract_change(
    session: Session,
    principal: Principal,
    change_id: uuid.UUID,
    payload: ContractChangeCreate,
) -> ContractChangeOut:
    contract, change = _lock_change_in_contract_order(session, principal, change_id)
    ensure_project_visible(session, principal, contract.project_id, permission="contract.manage")
    if change.status != "draft":
        raise ConflictError("Only draft changes can be edited", code="invalid_state")
    delta = _money(payload.amount_delta)
    proposed = _money(contract.current_amount + delta)
    if proposed < ZERO:
        raise ValidationError(
            "proposed_amount must not be negative", code="negative_proposed_amount"
        )
    change.change_type = payload.change_type
    change.change_reason = payload.change_reason
    change.amount_delta = delta
    change.proposed_amount = proposed
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="contract_change.updated",
        resource_type="contract_change",
        resource_id=change.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={
            "project_id": str(contract.project_id),
            "contract_id": str(contract.id),
            "amount_delta": str(delta),
        },
    )
    session.flush()
    out = ContractChangeOut.model_validate(change)
    session.commit()
    return out


def submit_contract_change(
    session: Session,
    principal: Principal,
    change_id: uuid.UUID,
) -> ContractChangeOut:
    contract, change = _lock_change_in_contract_order(session, principal, change_id)
    ensure_project_visible(session, principal, contract.project_id, permission="contract.manage")
    if change.status != "draft":
        raise ConflictError("Only draft changes can be submitted", code="invalid_state")
    proposed = _money(contract.current_amount + change.amount_delta)
    if proposed < ZERO:
        raise ValidationError(
            "proposed_amount must not be negative", code="negative_proposed_amount"
        )
    change.proposed_amount = proposed
    change.status = "submitted"
    change.submitted_by = principal.user_id
    change.submitted_at = datetime.now().astimezone()
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="contract_change.submitted",
        resource_type="contract_change",
        resource_id=change.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={
            "project_id": str(contract.project_id),
            "contract_id": str(contract.id),
            "amount_delta": str(change.amount_delta),
        },
    )
    session.flush()
    out = ContractChangeOut.model_validate(change)
    session.commit()
    return out


def review_contract_change(
    session: Session,
    principal: Principal,
    change_id: uuid.UUID,
    payload: ContractReview,
) -> ContractChangeOut:
    contract, change = _lock_change_in_contract_order(session, principal, change_id)
    ensure_project_visible(session, principal, contract.project_id, permission="contract.review")
    if change.status != "submitted":
        raise ConflictError("Contract change is not awaiting review", code="invalid_state")
    now = datetime.now().astimezone()
    change.reviewed_by = principal.user_id
    change.reviewed_at = now
    change.review_comment = payload.comment
    if payload.approve:
        new_amount = _money(contract.current_amount + change.amount_delta)
        if new_amount < ZERO:
            raise ValidationError(
                "Approved change would make contract amount negative",
                code="negative_contract_amount",
            )
        planned = _planned_total(session, contract.id, principal.tenant_id)
        if planned > new_amount:
            raise ConflictError(
                "Approved change would make contract amount lower than planned payments",
                code="change_conflicts_with_payment_plans",
            )
        received = _active_receipt_total(session, contract.id, principal.tenant_id)
        if received > new_amount:
            raise ConflictError(
                "Approved change would make contract amount lower than received payments",
                code="change_below_received",
            )
        contract.current_amount = new_amount
        change.status = "approved"
        change.effective_at = now
        _add_version(
            session,
            contract,
            summary=(f"change {change.change_no} approved: {change.amount_delta} -> {new_amount}"),
            actor_user_id=principal.user_id,
        )
    else:
        change.status = "rejected"
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="contract_change.reviewed",
        resource_type="contract_change",
        resource_id=change.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        result="success" if payload.approve else "rejected",
        reason=payload.comment,
        metadata={
            "project_id": str(contract.project_id),
            "contract_id": str(contract.id),
            "approve": payload.approve,
            "amount_delta": str(change.amount_delta),
            "contract_current_amount": str(contract.current_amount),
        },
    )
    session.flush()
    out = ContractChangeOut.model_validate(change)
    session.commit()
    return out


def _plan_status(plan: PaymentPlan, received: Decimal, today: date) -> str:
    if plan.status == "cancelled":
        return "cancelled"
    remaining = _money(plan.planned_amount - received)
    if remaining <= ZERO:
        return "received"
    if plan.planned_date < today:
        return "overdue"
    if received > ZERO:
        return "partially_received"
    return "pending"


def _plan_out(plan: PaymentPlan, received: Decimal, today: date) -> PaymentPlanOut:
    remaining = _money(plan.planned_amount - received)
    return PaymentPlanOut(
        id=plan.id,
        tenant_id=plan.tenant_id,
        contract_id=plan.contract_id,
        plan_no=plan.plan_no,
        installment_name=plan.installment_name,
        planned_amount=plan.planned_amount,
        planned_date=plan.planned_date,
        condition_description=plan.condition_description,
        status=_plan_status(plan, received, today),
        received_amount=received,
        remaining_amount=remaining if remaining > ZERO else ZERO,
        created_at=plan.created_at,
        updated_at=plan.updated_at,
    )


def _plan_received_map(
    session: Session, tenant_id: uuid.UUID, plan_ids: list[uuid.UUID]
) -> dict[uuid.UUID, Decimal]:
    if not plan_ids:
        return {}
    rows = session.execute(
        select(
            PaymentReceipt.payment_plan_id,
            func.coalesce(func.sum(PaymentReceipt.received_amount), 0),
        )
        .where(
            PaymentReceipt.tenant_id == tenant_id,
            PaymentReceipt.payment_plan_id.in_(plan_ids),
            PaymentReceipt.status == "active",
        )
        .group_by(PaymentReceipt.payment_plan_id)
    ).all()
    return {row[0]: _money(Decimal(row[1])) for row in rows}


def list_payment_plans(
    session: Session, principal: Principal, contract_id: uuid.UUID
) -> list[PaymentPlanOut]:
    contract = _get_contract(session, principal.tenant_id, contract_id)
    ensure_project_visible(session, principal, contract.project_id, permission="payment.read")
    plans = (
        session.execute(
            select(PaymentPlan)
            .where(
                PaymentPlan.tenant_id == principal.tenant_id,
                PaymentPlan.contract_id == contract_id,
            )
            .order_by(PaymentPlan.planned_date.asc(), PaymentPlan.plan_no.asc())
        )
        .scalars()
        .all()
    )
    received = _plan_received_map(session, principal.tenant_id, [p.id for p in plans])
    today = date.today()
    return [_plan_out(p, received.get(p.id, ZERO), today) for p in plans]


def create_payment_plan(
    session: Session,
    principal: Principal,
    contract_id: uuid.UUID,
    payload: PaymentPlanCreate,
) -> PaymentPlanOut:
    contract = session.execute(
        select(Contract)
        .where(Contract.id == contract_id, Contract.tenant_id == principal.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if contract is None:
        raise NotFoundError("Contract not found")
    ensure_project_visible(session, principal, contract.project_id, permission="payment.manage")
    if contract.status != "active":
        raise ConflictError("Payments require an active contract", code="invalid_contract_state")
    amount = _money(payload.planned_amount)
    planned = _planned_total(session, contract.id, principal.tenant_id)
    if planned + amount > contract.current_amount:
        raise ConflictError(
            "Planned payments would exceed the current contract amount",
            code="plan_exceeds_contract",
        )
    plan_no = payload.plan_no
    if not plan_no:
        count = session.execute(
            select(func.count())
            .select_from(PaymentPlan)
            .where(
                PaymentPlan.tenant_id == principal.tenant_id,
                PaymentPlan.contract_id == contract.id,
            )
        ).scalar_one()
        plan_no = f"PLAN-{int(count) + 1:04d}"
    exists = session.execute(
        select(PaymentPlan.id).where(
            PaymentPlan.tenant_id == principal.tenant_id,
            PaymentPlan.contract_id == contract.id,
            PaymentPlan.plan_no == plan_no,
        )
    ).scalar_one_or_none()
    if exists is not None:
        raise ConflictError("Payment plan number already exists", code="plan_no_exists")
    plan = PaymentPlan(
        tenant_id=principal.tenant_id,
        contract_id=contract.id,
        plan_no=plan_no,
        installment_name=payload.installment_name,
        planned_amount=amount,
        planned_date=payload.planned_date,
        condition_description=payload.condition_description,
        status="pending",
        created_by=principal.user_id,
    )
    session.add(plan)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError("Payment plan number already exists", code="plan_no_exists") from exc
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="payment_plan.created",
        resource_type="payment_plan",
        resource_id=plan.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={
            "project_id": str(contract.project_id),
            "contract_id": str(contract.id),
            "plan_no": plan.plan_no,
            "planned_amount": str(amount),
        },
    )
    out = _plan_out(plan, ZERO, date.today())
    session.commit()
    return out


def update_payment_plan(
    session: Session,
    principal: Principal,
    plan_id: uuid.UUID,
    payload: PaymentPlanUpdate,
) -> PaymentPlanOut:
    contract_id = session.execute(
        select(PaymentPlan.contract_id).where(
            PaymentPlan.id == plan_id,
            PaymentPlan.tenant_id == principal.tenant_id,
        )
    ).scalar_one_or_none()
    if contract_id is None:
        raise NotFoundError("Payment plan not found")
    # Canonical lock order: contract -> payment plan (never plan -> contract).
    contract = _get_contract_locked(session, principal.tenant_id, contract_id)
    ensure_project_visible(session, principal, contract.project_id, permission="payment.manage")
    plan = session.execute(
        select(PaymentPlan)
        .where(PaymentPlan.id == plan_id, PaymentPlan.tenant_id == principal.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if plan is None:
        raise NotFoundError("Payment plan not found")
    if plan.status == "cancelled":
        raise ConflictError("Cancelled payment plan cannot be changed", code="invalid_state")
    if payload.cancelled:
        received = _plan_received_map(session, principal.tenant_id, [plan.id]).get(plan.id, ZERO)
        if received > ZERO:
            raise ConflictError(
                "Payment plan with receipts cannot be cancelled", code="plan_has_receipts"
            )
        plan.status = "cancelled"
    else:
        if payload.planned_amount is not None:
            amount = _money(payload.planned_amount)
            received = _plan_received_map(session, principal.tenant_id, [plan.id]).get(
                plan.id, ZERO
            )
            if amount < received:
                raise ConflictError(
                    "Planned amount cannot be lower than received amount",
                    code="plan_below_received",
                )
            planned_other = _planned_total(
                session, contract.id, principal.tenant_id, exclude=plan.id
            )
            if planned_other + amount > contract.current_amount:
                raise ConflictError(
                    "Planned payments would exceed the current contract amount",
                    code="plan_exceeds_contract",
                )
            plan.planned_amount = amount
        if payload.installment_name is not None:
            plan.installment_name = payload.installment_name
        if payload.planned_date is not None:
            plan.planned_date = payload.planned_date
        if "condition_description" in payload.model_fields_set:
            plan.condition_description = payload.condition_description
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="payment_plan.updated",
        resource_type="payment_plan",
        resource_id=plan.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={
            "project_id": str(contract.project_id),
            "contract_id": str(contract.id),
            "status": plan.status,
            "planned_amount": str(plan.planned_amount),
        },
    )
    session.flush()
    received_map = _plan_received_map(session, principal.tenant_id, [plan.id])
    out = _plan_out(plan, received_map.get(plan.id, ZERO), date.today())
    session.commit()
    return out


def list_receipts(
    session: Session, principal: Principal, contract_id: uuid.UUID
) -> list[PaymentReceiptOut]:
    contract = _get_contract(session, principal.tenant_id, contract_id)
    ensure_project_visible(session, principal, contract.project_id, permission="payment.read")
    receipts = (
        session.execute(
            select(PaymentReceipt)
            .where(
                PaymentReceipt.tenant_id == principal.tenant_id,
                PaymentReceipt.contract_id == contract_id,
            )
            .order_by(PaymentReceipt.received_at.desc(), PaymentReceipt.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [PaymentReceiptOut.model_validate(r) for r in receipts]


def register_receipt(
    session: Session,
    principal: Principal,
    contract_id: uuid.UUID,
    payload: PaymentReceiptCreate,
    *,
    idempotency_key: str | None = None,
) -> PaymentReceiptOut:
    contract = session.execute(
        select(Contract)
        .where(Contract.id == contract_id, Contract.tenant_id == principal.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if contract is None:
        raise NotFoundError("Contract not found")
    ensure_project_visible(session, principal, contract.project_id, permission="payment.manage")
    locked_contract_id = contract.id
    amount = _money(payload.received_amount)
    fingerprint = _receipt_fingerprint(
        contract_id=locked_contract_id,
        payment_plan_id=payload.payment_plan_id,
        receipt_no=payload.receipt_no,
        received_amount=amount,
        received_at=payload.received_at,
        payment_method=payload.payment_method,
        reference_no=payload.reference_no,
        description=payload.description,
    )
    if idempotency_key:
        replay = _resolve_idempotent_replay(
            session,
            tenant_id=principal.tenant_id,
            idempotency_key=idempotency_key,
            contract_id=locked_contract_id,
            fingerprint=fingerprint,
            payload=payload,
            amount=amount,
        )
        if replay is not None:
            # Same tenant + same key + same business request: return the original
            # record (even a reversed one) instead of creating a second receipt.
            return replay
    if contract.status != "active":
        raise ConflictError("Receipts require an active contract", code="invalid_contract_state")
    plan: PaymentPlan | None = None
    if payload.payment_plan_id is not None:
        plan = session.execute(
            select(PaymentPlan)
            .where(
                PaymentPlan.id == payload.payment_plan_id,
                PaymentPlan.tenant_id == principal.tenant_id,
                PaymentPlan.contract_id == contract.id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if plan is None:
            raise NotFoundError("Payment plan not found")
        if plan.status == "cancelled":
            raise ConflictError("Payment plan is cancelled", code="plan_cancelled")
        plan_received = _plan_received_map(session, principal.tenant_id, [plan.id]).get(
            plan.id, ZERO
        )
        if plan_received + amount > plan.planned_amount:
            raise ConflictError(
                "Receipt exceeds the payment plan remaining amount",
                code="plan_over_received",
            )
    total = _active_receipt_total(session, contract.id, principal.tenant_id)
    if total + amount > contract.current_amount:
        raise ConflictError("Receipt would exceed the current contract amount", code="over_receipt")
    exists = session.execute(
        select(PaymentReceipt.id).where(
            PaymentReceipt.tenant_id == principal.tenant_id,
            PaymentReceipt.contract_id == contract.id,
            PaymentReceipt.receipt_no == payload.receipt_no,
        )
    ).scalar_one_or_none()
    if exists is not None:
        raise ConflictError("Receipt number already exists", code="receipt_no_exists")
    receipt = PaymentReceipt(
        tenant_id=principal.tenant_id,
        contract_id=contract.id,
        payment_plan_id=plan.id if plan is not None else None,
        receipt_no=payload.receipt_no,
        received_amount=amount,
        received_at=payload.received_at,
        payment_method=payload.payment_method,
        reference_no=payload.reference_no,
        description=payload.description,
        status="active",
        idempotency_key=idempotency_key,
        request_fingerprint=fingerprint,
        recorded_by=principal.user_id,
    )
    session.add(receipt)
    try:
        session.flush()
    except IntegrityError as exc:
        # A concurrent request won the race. Roll back this transaction and
        # re-read the committed winner so the client sees the real outcome
        # instead of a generic 500 or a partial write.
        session.rollback()
        # SET LOCAL tenant settings were dropped by the rollback: re-bind before
        # the recovery read so RLS keeps filtering by tenant.
        bind_tenant_tx(session, principal.tenant_id, principal.user_id, principal.membership_id)
        constraint = getattr(getattr(exc, "orig", None), "constraint_name", None)
        if constraint == "uq_payment_receipts_contract_no":
            raise ConflictError("Receipt number already exists", code="receipt_no_exists") from exc
        if idempotency_key:
            replay = _resolve_idempotent_replay(
                session,
                tenant_id=principal.tenant_id,
                idempotency_key=idempotency_key,
                contract_id=locked_contract_id,
                fingerprint=fingerprint,
                payload=payload,
                amount=amount,
            )
            if replay is not None:
                return replay
            raise ConflictError(
                "Idempotency key is being processed concurrently",
                code="idempotency_key_conflict",
            ) from exc
        raise ConflictError("Receipt already exists", code="receipt_exists") from exc
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="payment_receipt.recorded",
        resource_type="payment_receipt",
        resource_id=receipt.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={
            "project_id": str(contract.project_id),
            "contract_id": str(contract.id),
            "payment_plan_id": str(plan.id) if plan else None,
            "receipt_no": receipt.receipt_no,
            "received_amount": str(amount),
        },
    )
    session.flush()
    out = PaymentReceiptOut.model_validate(receipt)
    session.commit()
    return out


def reverse_receipt(
    session: Session,
    principal: Principal,
    receipt_id: uuid.UUID,
    reason: str,
) -> PaymentReceiptOut:
    ref = session.execute(
        select(PaymentReceipt.contract_id, PaymentReceipt.payment_plan_id).where(
            PaymentReceipt.id == receipt_id,
            PaymentReceipt.tenant_id == principal.tenant_id,
        )
    ).one_or_none()
    if ref is None:
        raise NotFoundError("Receipt not found")
    # Canonical lock order: contract -> payment plan -> receipt.
    contract = _get_contract_locked(session, principal.tenant_id, ref.contract_id)
    ensure_project_visible(session, principal, contract.project_id, permission="payment.manage")
    if ref.payment_plan_id is not None:
        session.execute(
            select(PaymentPlan)
            .where(
                PaymentPlan.id == ref.payment_plan_id,
                PaymentPlan.tenant_id == principal.tenant_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
    receipt = session.execute(
        select(PaymentReceipt)
        .where(PaymentReceipt.id == receipt_id, PaymentReceipt.tenant_id == principal.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if receipt is None:
        raise NotFoundError("Receipt not found")
    if receipt.status != "active":
        raise ConflictError("Receipt is already reversed", code="invalid_state")
    receipt.status = "reversed"
    receipt.reversed_at = datetime.now().astimezone()
    receipt.reversed_by = principal.user_id
    receipt.reversal_reason = reason
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="payment_receipt.reversed",
        resource_type="payment_receipt",
        resource_id=receipt.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        reason=reason,
        metadata={
            "project_id": str(contract.project_id),
            "contract_id": str(contract.id),
            "receipt_no": receipt.receipt_no,
            "received_amount": str(receipt.received_amount),
        },
    )
    session.flush()
    out = PaymentReceiptOut.model_validate(receipt)
    session.commit()
    return out


def payment_summary(
    session: Session, principal: Principal, contract_id: uuid.UUID
) -> ContractPaymentSummary:
    contract = _get_contract(session, principal.tenant_id, contract_id)
    ensure_project_visible(session, principal, contract.project_id, permission="payment.read")
    received = _active_receipt_total(session, contract.id, principal.tenant_id)
    planned = _planned_total(session, contract.id, principal.tenant_id)
    return ContractPaymentSummary(
        contract_id=contract.id,
        current_amount=contract.current_amount,
        planned_amount=planned,
        received_amount=received,
        outstanding_amount=_money(contract.current_amount - received),
        currency=contract.currency,
    )
