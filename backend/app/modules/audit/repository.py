"""Audit event repository."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditEvent


def add_event(session: Session, event: AuditEvent) -> AuditEvent:
    session.add(event)
    session.flush()
    return event


def list_events(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    action: str | None = None,
    resource_type: str | None = None,
    resource_id: uuid.UUID | None = None,
    actor_user_id: uuid.UUID | None = None,
    result: str | None = None,
    permission: str | None = None,
    occurred_from: datetime | None = None,
    occurred_to: datetime | None = None,
    offset: int = 0,
    limit: int = 20,
) -> tuple[list[AuditEvent], int]:
    conditions = [AuditEvent.tenant_id == tenant_id]
    if action:
        conditions.append(AuditEvent.action == action)
    if resource_type:
        conditions.append(AuditEvent.resource_type == resource_type)
    if resource_id:
        conditions.append(AuditEvent.resource_id == resource_id)
    if actor_user_id:
        conditions.append(AuditEvent.actor_user_id == actor_user_id)
    if result:
        conditions.append(AuditEvent.result == result)
    if permission:
        conditions.append(AuditEvent.event_metadata["permission"].astext == permission)
    if occurred_from:
        conditions.append(AuditEvent.occurred_at >= occurred_from)
    if occurred_to:
        conditions.append(AuditEvent.occurred_at <= occurred_to)

    total = session.execute(
        select(func.count()).select_from(AuditEvent).where(*conditions)
    ).scalar_one()
    rows = (
        session.execute(
            select(AuditEvent)
            .where(*conditions)
            .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return list(rows), total
