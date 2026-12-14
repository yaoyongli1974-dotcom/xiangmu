"""Equipment, point, binding and construction record repository."""

from __future__ import annotations

import uuid

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.modules.engineering.models import EngineeringSystem
from app.modules.equipment.models import (
    ConstructionRecord,
    Equipment,
    EquipmentPointBinding,
    LocationPoint,
)

# --- Equipment ---------------------------------------------------------------

def list_equipment(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    system_id: uuid.UUID | None,
    status: str | None,
    query: str | None,
    offset: int,
    limit: int,
) -> tuple[list[Equipment], int]:
    stmt: Select[tuple[Equipment]] = select(Equipment).where(
        Equipment.tenant_id == tenant_id, Equipment.project_id == project_id
    )
    if system_id is not None:
        stmt = stmt.where(Equipment.system_id == system_id)
    if status:
        stmt = stmt.where(Equipment.status == status)
    if query:
        like = f"%{query}%"
        stmt = stmt.where(Equipment.name.ilike(like) | Equipment.code.ilike(like))
    total = session.execute(
        select(func.count()).select_from(stmt.subquery())
    ).scalar_one()
    rows = list(
        session.execute(
            stmt.order_by(Equipment.code).offset(offset).limit(limit)
        ).scalars()
    )
    return rows, total


def get_equipment(
    session: Session, tenant_id: uuid.UUID, equipment_id: uuid.UUID
) -> Equipment | None:
    return session.execute(
        select(Equipment).where(
            Equipment.id == equipment_id, Equipment.tenant_id == tenant_id
        )
    ).scalar_one_or_none()


def get_equipment_for_update(
    session: Session, tenant_id: uuid.UUID, equipment_id: uuid.UUID
) -> Equipment | None:
    """Row-locked read used by the status state machine (concurrency safety)."""
    return session.execute(
        select(Equipment)
        .where(Equipment.id == equipment_id, Equipment.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()


def equipment_by_code(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, code: str
) -> Equipment | None:
    return session.execute(
        select(Equipment).where(
            Equipment.tenant_id == tenant_id,
            Equipment.project_id == project_id,
            Equipment.code == code,
        )
    ).scalar_one_or_none()


# --- Points ------------------------------------------------------------------

def list_points(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    system_id: uuid.UUID | None,
    status: str | None,
    query: str | None,
    offset: int,
    limit: int,
) -> tuple[list[LocationPoint], int]:
    stmt: Select[tuple[LocationPoint]] = select(LocationPoint).where(
        LocationPoint.tenant_id == tenant_id, LocationPoint.project_id == project_id
    )
    if system_id is not None:
        stmt = stmt.where(LocationPoint.system_id == system_id)
    if status:
        stmt = stmt.where(LocationPoint.status == status)
    if query:
        like = f"%{query}%"
        stmt = stmt.where(LocationPoint.name.ilike(like) | LocationPoint.code.ilike(like))
    total = session.execute(
        select(func.count()).select_from(stmt.subquery())
    ).scalar_one()
    rows = list(
        session.execute(stmt.order_by(LocationPoint.code).offset(offset).limit(limit)).scalars()
    )
    return rows, total


def get_point(
    session: Session, tenant_id: uuid.UUID, point_id: uuid.UUID
) -> LocationPoint | None:
    return session.execute(
        select(LocationPoint).where(
            LocationPoint.id == point_id, LocationPoint.tenant_id == tenant_id
        )
    ).scalar_one_or_none()


def get_point_for_update(
    session: Session, tenant_id: uuid.UUID, point_id: uuid.UUID
) -> LocationPoint | None:
    """Row-locked read used by the status state machine (concurrency safety)."""
    return session.execute(
        select(LocationPoint)
        .where(LocationPoint.id == point_id, LocationPoint.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()


def point_by_code(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, code: str
) -> LocationPoint | None:
    return session.execute(
        select(LocationPoint).where(
            LocationPoint.tenant_id == tenant_id,
            LocationPoint.project_id == project_id,
            LocationPoint.code == code,
        )
    ).scalar_one_or_none()


def system_by_code(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, code: str
) -> EngineeringSystem | None:
    return session.execute(
        select(EngineeringSystem).where(
            EngineeringSystem.tenant_id == tenant_id,
            EngineeringSystem.project_id == project_id,
            EngineeringSystem.code == code,
            EngineeringSystem.deleted_at.is_(None),
        )
    ).scalar_one_or_none()


# --- Binding -----------------------------------------------------------------

def get_binding(
    session: Session, tenant_id: uuid.UUID, equipment_id: uuid.UUID, point_id: uuid.UUID
) -> EquipmentPointBinding | None:
    return session.execute(
        select(EquipmentPointBinding).where(
            EquipmentPointBinding.tenant_id == tenant_id,
            EquipmentPointBinding.equipment_id == equipment_id,
            EquipmentPointBinding.point_id == point_id,
        )
    ).scalar_one_or_none()


def list_bindings(
    session: Session, tenant_id: uuid.UUID, equipment_id: uuid.UUID
) -> list[EquipmentPointBinding]:
    return list(
        session.execute(
            select(EquipmentPointBinding)
            .where(
                EquipmentPointBinding.tenant_id == tenant_id,
                EquipmentPointBinding.equipment_id == equipment_id,
            )
            .order_by(EquipmentPointBinding.created_at)
        ).scalars()
    )


def get_binding_by_id(
    session: Session, tenant_id: uuid.UUID, binding_id: uuid.UUID
) -> EquipmentPointBinding | None:
    return session.execute(
        select(EquipmentPointBinding).where(
            EquipmentPointBinding.id == binding_id,
            EquipmentPointBinding.tenant_id == tenant_id,
        )
    ).scalar_one_or_none()


# --- Construction records ----------------------------------------------------

def list_records(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    point_id: uuid.UUID | None,
    equipment_id: uuid.UUID | None,
    task_id: uuid.UUID | None = None,
    status: str | None = None,
    offset: int,
    limit: int,
) -> tuple[list[ConstructionRecord], int]:
    stmt: Select[tuple[ConstructionRecord]] = select(ConstructionRecord).where(
        ConstructionRecord.tenant_id == tenant_id,
        ConstructionRecord.project_id == project_id,
    )
    if point_id is not None:
        stmt = stmt.where(ConstructionRecord.point_id == point_id)
    if equipment_id is not None:
        stmt = stmt.where(ConstructionRecord.equipment_id == equipment_id)
    if task_id is not None:
        stmt = stmt.where(ConstructionRecord.task_id == task_id)
    if status:
        stmt = stmt.where(ConstructionRecord.status == status)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = list(
        session.execute(
            stmt.order_by(ConstructionRecord.recorded_at.desc()).offset(offset).limit(limit)
        ).scalars()
    )
    return rows, total


def get_record(
    session: Session, tenant_id: uuid.UUID, record_id: uuid.UUID
) -> ConstructionRecord | None:
    return session.execute(
        select(ConstructionRecord).where(
            ConstructionRecord.id == record_id, ConstructionRecord.tenant_id == tenant_id
        )
    ).scalar_one_or_none()


def get_record_for_update(
    session: Session, tenant_id: uuid.UUID, record_id: uuid.UUID
) -> ConstructionRecord | None:
    """Row-locked read used by the status state machine (concurrency safety)."""
    return session.execute(
        select(ConstructionRecord)
        .where(ConstructionRecord.id == record_id, ConstructionRecord.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()


def existing_equipment_codes(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, codes: set[str]
) -> set[str]:
    """Return the subset of ``codes`` already present (index-backed IN query)."""
    if not codes:
        return set()
    return set(
        session.execute(
            select(Equipment.code).where(
                Equipment.tenant_id == tenant_id,
                Equipment.project_id == project_id,
                Equipment.code.in_(codes),
            )
        ).scalars()
    )


def existing_point_codes(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, codes: set[str]
) -> set[str]:
    if not codes:
        return set()
    return set(
        session.execute(
            select(LocationPoint.code).where(
                LocationPoint.tenant_id == tenant_id,
                LocationPoint.project_id == project_id,
                LocationPoint.code.in_(codes),
            )
        ).scalars()
    )
