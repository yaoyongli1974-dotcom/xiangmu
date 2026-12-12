"""Organization repository."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.organization.models import Organization


def list_all(session: Session, tenant_id: uuid.UUID) -> list[Organization]:
    return list(
        session.execute(
            select(Organization)
            .where(Organization.tenant_id == tenant_id, Organization.deleted_at.is_(None))
            .order_by(Organization.path)
        ).scalars()
    )


def get(session: Session, tenant_id: uuid.UUID, org_id: uuid.UUID) -> Organization | None:
    return session.execute(
        select(Organization).where(
            Organization.id == org_id,
            Organization.tenant_id == tenant_id,
            Organization.deleted_at.is_(None),
        )
    ).scalar_one_or_none()


def child_count(session: Session, tenant_id: uuid.UUID, org_id: uuid.UUID) -> int:
    return session.execute(
        select(func.count())
        .select_from(Organization)
        .where(
            Organization.tenant_id == tenant_id,
            Organization.parent_id == org_id,
            Organization.deleted_at.is_(None),
        )
    ).scalar_one()
