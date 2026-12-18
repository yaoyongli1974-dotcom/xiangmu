"""Unified cost collection: commitments (effective/pending) and actual entries.

Called by domain services inside their transaction; owns only cost-domain
tables and never locks back on source tables.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.modules.cost.models import CostCommitment, CostCommitmentHistory, CostEntry
from app.modules.v010_common import ZERO, q2


def _commitment_snapshot(c: CostCommitment) -> dict[str, Any]:
    return {
        "source_domain": c.source_domain,
        "source_id": str(c.source_id),
        "source_line_id": str(c.source_line_id),
        "source_version": c.source_version,
        "cost_category_id": str(c.cost_category_id),
        "wbs_node_id": str(c.wbs_node_id) if c.wbs_node_id else None,
        "commitment_amount": str(c.commitment_amount),
        "fulfilled_amount": str(c.fulfilled_amount),
        "status": c.status,
        "fulfilled_basis": c.fulfilled_basis,
    }


def _history(
    session: Session, c: CostCommitment, action: str, actor_id: uuid.UUID | None, previous: dict[str, Any] | None = None
) -> None:
    session.add(
        CostCommitmentHistory(
            tenant_id=c.tenant_id,
            project_id=c.project_id,
            commitment_id=c.id,
            action=action,
            snapshot={"before": previous, "after": _commitment_snapshot(c)},
            actor_user_id=actor_id,
        )
    )


def get_commitment(
    session: Session, tenant_id: uuid.UUID, source_domain: str, source_id: uuid.UUID, source_line_id: uuid.UUID
) -> CostCommitment | None:
    return session.execute(
        select(CostCommitment).where(
            CostCommitment.tenant_id == tenant_id,
            CostCommitment.source_domain == source_domain,
            CostCommitment.source_id == source_id,
            CostCommitment.source_line_id == source_line_id,
        )
    ).scalar_one_or_none()


def post_commitment(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    source_domain: str,
    source_id: uuid.UUID,
    source_line_id: uuid.UUID,
    source_version: int,
    cost_category_id: uuid.UUID,
    wbs_node_id: uuid.UUID | None,
    amount: Decimal,
    currency: str,
    actor_id: uuid.UUID | None,
    fulfilled_basis: str = "none",
) -> CostCommitment:
    amount = q2(amount)
    if amount < 0:
        raise ConflictError("Commitment amount cannot be negative", code="negative_commitment")
    existing = get_commitment(session, tenant_id, source_domain, source_id, source_line_id)
    if existing is not None:
        if q2(existing.commitment_amount) != amount or existing.status != "active":
            raise ConflictError("Commitment already posted with different amount/state", code="commitment_conflict")
        return existing
    row = CostCommitment(
        tenant_id=tenant_id,
        project_id=project_id,
        source_domain=source_domain,
        source_id=source_id,
        source_line_id=source_line_id,
        source_version=source_version,
        cost_category_id=cost_category_id,
        wbs_node_id=wbs_node_id,
        commitment_amount=amount,
        fulfilled_amount=ZERO,
        currency=currency,
        status="active",
        fulfilled_basis=fulfilled_basis,
    )
    session.add(row)
    session.flush()
    _history(session, row, "posted", actor_id)
    return row


def adjust_commitment(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    source_domain: str,
    source_id: uuid.UUID,
    source_line_id: uuid.UUID,
    amount: Decimal,
    source_version: int | None,
    actor_id: uuid.UUID | None,
    cost_category_id: uuid.UUID | None = None,
    wbs_node_id: uuid.UUID | None = None,
) -> CostCommitment | None:
    row = get_commitment(session, tenant_id, source_domain, source_id, source_line_id)
    if row is None:
        return None
    previous = _commitment_snapshot(row)
    amount = q2(amount)
    if amount < row.fulfilled_amount:
        raise ConflictError(
            "Commitment amount cannot fall below fulfilled amount", code="commitment_below_fulfilled"
        )
    row.commitment_amount = amount
    if source_version is not None:
        row.source_version = source_version
    if cost_category_id is not None:
        row.cost_category_id = cost_category_id
    if wbs_node_id is not None:
        row.wbs_node_id = wbs_node_id
    if row.fulfilled_amount >= row.commitment_amount and row.commitment_amount > 0:
        row.status = "closed"
    else:
        row.status = "active"
    session.flush()
    _history(session, row, "adjusted", actor_id, previous)
    return row


def fulfil_commitment(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    source_domain: str,
    source_id: uuid.UUID,
    source_line_id: uuid.UUID,
    delta_amount: Decimal,
    actor_id: uuid.UUID | None,
) -> CostCommitment | None:
    row = get_commitment(session, tenant_id, source_domain, source_id, source_line_id)
    if row is None:
        return None
    previous = _commitment_snapshot(row)
    new_fulfilled = q2(row.fulfilled_amount + q2(delta_amount))
    if new_fulfilled > row.commitment_amount:
        new_fulfilled = row.commitment_amount
    row.fulfilled_amount = max(new_fulfilled, ZERO)
    if row.fulfilled_amount >= row.commitment_amount:
        row.status = "closed"
    session.flush()
    _history(session, row, "fulfilled", actor_id, previous)
    return row


def close_commitment(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    source_domain: str,
    source_id: uuid.UUID,
    source_line_id: uuid.UUID,
    actor_id: uuid.UUID | None,
    cancelled: bool = False,
) -> CostCommitment | None:
    """Release the unfulfilled part (cancel/terminate/close)."""
    row = get_commitment(session, tenant_id, source_domain, source_id, source_line_id)
    if row is None or row.status != "active":
        return row
    previous = _commitment_snapshot(row)
    if row.fulfilled_amount == 0 and not cancelled:
        row.status = "closed"
    elif row.fulfilled_amount >= row.commitment_amount:
        row.status = "closed"
    else:
        row.status = "cancelled" if cancelled else "closed"
    session.flush()
    _history(session, row, "cancelled" if cancelled else "closed", actor_id, previous)
    return row


def get_entry_by_source(
    session: Session,
    tenant_id: uuid.UUID,
    source_domain: str,
    source_id: uuid.UUID,
    source_line_id: uuid.UUID,
    entry_type: str = "actual",
) -> CostEntry | None:
    return session.execute(
        select(CostEntry).where(
            CostEntry.tenant_id == tenant_id,
            CostEntry.source_domain == source_domain,
            CostEntry.source_id == source_id,
            CostEntry.source_line_id == source_line_id,
            CostEntry.entry_type == entry_type,
        )
    ).scalar_one_or_none()


def post_actual(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    source_domain: str,
    source_id: uuid.UUID,
    source_line_id: uuid.UUID,
    source_version: int,
    cost_category_id: uuid.UUID,
    wbs_node_id: uuid.UUID | None,
    amount: Decimal,
    occurred_at: date,
    currency: str,
    actor_id: uuid.UUID | None,
    description: str | None = None,
) -> CostEntry:
    amount = q2(amount)
    if amount <= 0:
        raise ConflictError("Actual cost amount must be positive", code="non_positive_actual")
    existing = get_entry_by_source(session, tenant_id, source_domain, source_id, source_line_id)
    if existing is not None:
        if q2(existing.amount) != amount:
            raise ConflictError("Actual cost already posted with different amount", code="cost_entry_conflict")
        return existing
    row = CostEntry(
        tenant_id=tenant_id,
        project_id=project_id,
        entry_no=f"CE-{uuid.uuid4().hex[:12].upper()}",
        entry_type="actual",
        source_domain=source_domain,
        source_id=source_id,
        source_line_id=source_line_id,
        source_version=source_version,
        cost_category_id=cost_category_id,
        wbs_node_id=wbs_node_id,
        amount=amount,
        currency=currency,
        occurred_at=occurred_at,
        status="posted",
        description=description,
        created_by=actor_id,
    )
    session.add(row)
    session.flush()
    return row


def reverse_actual(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    original_entry_id: uuid.UUID | None,
    source_domain: str,
    source_id: uuid.UUID,
    source_line_id: uuid.UUID,
    amount: Decimal,
    occurred_at: date,
    actor_id: uuid.UUID | None,
    description: str | None = None,
) -> CostEntry:
    amount = q2(amount)
    if amount <= 0:
        raise ConflictError("Reversal amount must be positive", code="non_positive_reversal")
    if original_entry_id is None:
        raise NotFoundError("Original cost entry required for reversal")
    original = session.execute(
        select(CostEntry).where(
            CostEntry.id == original_entry_id, CostEntry.tenant_id == tenant_id
        )
    ).scalar_one_or_none()
    if original is None:
        raise NotFoundError("Original cost entry not found")
    existing = session.execute(
        select(CostEntry).where(
            CostEntry.tenant_id == tenant_id, CostEntry.reverses_entry_id == original_entry_id
        )
    ).scalar_one_or_none()
    if existing is not None:
        if q2(existing.amount) != amount:
            raise ConflictError("Reversal already exists with different amount", code="reversal_conflict")
        return existing
    total_reversed = session.execute(
        select(CostEntry.amount).where(
            CostEntry.tenant_id == tenant_id, CostEntry.reverses_entry_id == original_entry_id
        )
    ).scalars().all()
    if q2(sum(total_reversed, ZERO) + amount) > original.amount:
        raise ConflictError("Reversal exceeds original cost entry amount", code="over_reversal")
    row = CostEntry(
        tenant_id=tenant_id,
        project_id=original.project_id,
        entry_no=f"CR-{uuid.uuid4().hex[:12].upper()}",
        entry_type="reversal",
        source_domain=source_domain,
        source_id=source_id,
        source_line_id=source_line_id,
        source_version=1,
        cost_category_id=original.cost_category_id,
        wbs_node_id=original.wbs_node_id,
        amount=amount,
        currency=original.currency,
        occurred_at=occurred_at,
        status="posted",
        reverses_entry_id=original.id,
        description=description,
        created_by=actor_id,
    )
    session.add(row)
    session.flush()
    return row
