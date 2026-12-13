"""Engineering system repository."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.engineering.models import EngineeringSystem


def list_all(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> list[EngineeringSystem]:
    return list(
        session.execute(
            select(EngineeringSystem)
            .where(
                EngineeringSystem.tenant_id == tenant_id,
                EngineeringSystem.project_id == project_id,
                EngineeringSystem.deleted_at.is_(None),
            )
            .order_by(EngineeringSystem.path)
        ).scalars()
    )


def get(
    session: Session, tenant_id: uuid.UUID, system_id: uuid.UUID
) -> EngineeringSystem | None:
    return session.execute(
        select(EngineeringSystem).where(
            EngineeringSystem.id == system_id,
            EngineeringSystem.tenant_id == tenant_id,
            EngineeringSystem.deleted_at.is_(None),
        )
    ).scalar_one_or_none()


def child_count(session: Session, tenant_id: uuid.UUID, system_id: uuid.UUID) -> int:
    return session.execute(
        select(func.count())
        .select_from(EngineeringSystem)
        .where(
            EngineeringSystem.tenant_id == tenant_id,
            EngineeringSystem.parent_id == system_id,
            EngineeringSystem.deleted_at.is_(None),
        )
    ).scalar_one()
