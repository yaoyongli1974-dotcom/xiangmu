"""Equipment, point, binding and construction record service (audited)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.equipment import repository as repo
from app.modules.equipment.models import (
    ConstructionRecord,
    Equipment,
    EquipmentPointBinding,
    LocationPoint,
)
from app.modules.equipment.schemas import (
    BindingCreate,
    BindingOut,
    ConstructionRecordCreate,
    ConstructionRecordOut,
    ConstructionRecordUpdate,
    EquipmentCreate,
    EquipmentImportResult,
    EquipmentImportRow,
    EquipmentOut,
    EquipmentUpdate,
    PointCreate,
    PointImportResult,
    PointImportRow,
    PointOut,
    PointUpdate,
)
from app.modules.project import repository as project_repo


def _equipment_out(e: Equipment) -> EquipmentOut:
    return EquipmentOut(
        id=e.id,
        tenant_id=e.tenant_id,
        project_id=e.project_id,
        system_id=e.system_id,
        code=e.code,
        name=e.name,
        category=e.category,
        spec=e.spec,
        model=e.model,
        brand=e.brand,
        unit=e.unit,
        quantity=e.quantity,
        status=e.status,
        remark=e.remark,
        creator_user_id=e.creator_user_id,
        created_at=e.created_at,
        updated_at=e.updated_at,
    )


def _point_out(p: LocationPoint) -> PointOut:
    return PointOut(
        id=p.id,
        tenant_id=p.tenant_id,
        project_id=p.project_id,
        system_id=p.system_id,
        code=p.code,
        name=p.name,
        floor=p.floor,
        area=p.area,
        room=p.room,
        location=p.location,
        status=p.status,
        remark=p.remark,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def _binding_out(b: EquipmentPointBinding) -> BindingOut:
    return BindingOut(
        id=b.id,
        tenant_id=b.tenant_id,
        equipment_id=b.equipment_id,
        point_id=b.point_id,
        quantity=b.quantity,
        status=b.status,
        created_at=b.created_at,
    )


def _record_out(r: ConstructionRecord) -> ConstructionRecordOut:
    return ConstructionRecordOut(
        id=r.id,
        tenant_id=r.tenant_id,
        project_id=r.project_id,
        point_id=r.point_id,
        equipment_id=r.equipment_id,
        task_id=r.task_id,
        record_type=r.record_type,
        content=r.content,
        progress=r.progress,
        status=r.status,
        recorded_by=r.recorded_by,
        recorded_at=r.recorded_at,
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


def _ensure_project(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> None:
    if project_repo.get_project(session, tenant_id, project_id) is None:
        raise NotFoundError("Project not found")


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
) -> tuple[list[EquipmentOut], int]:
    _ensure_project(session, tenant_id, project_id)
    rows, total = repo.list_equipment(
        session,
        tenant_id,
        project_id,
        system_id=system_id,
        status=status,
        query=query,
        offset=offset,
        limit=limit,
    )
    return [_equipment_out(row) for row in rows], total


def get_equipment(
    session: Session, tenant_id: uuid.UUID, equipment_id: uuid.UUID
) -> EquipmentOut:
    e = repo.get_equipment(session, tenant_id, equipment_id)
    if e is None:
        raise NotFoundError("Equipment not found")
    return _equipment_out(e)


def create_equipment(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: EquipmentCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> EquipmentOut:
    _ensure_project(session, tenant_id, project_id)
    e = Equipment(
        tenant_id=tenant_id,
        project_id=project_id,
        system_id=payload.system_id,
        code=payload.code,
        name=payload.name,
        category=payload.category,
        spec=payload.spec,
        model=payload.model,
        brand=payload.brand,
        unit=payload.unit,
        quantity=payload.quantity,
        status=payload.status,
        remark=payload.remark,
        creator_user_id=actor_user_id,
    )
    session.add(e)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            "Equipment code already exists in this project", code="equipment_code_exists"
        ) from exc
    out = _equipment_out(e)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="equipment.create",
        resource_type="equipment",
        resource_id=e.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "code": payload.code},
    )
    session.commit()
    return out


def update_equipment(
    session: Session,
    tenant_id: uuid.UUID,
    equipment_id: uuid.UUID,
    payload: EquipmentUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> EquipmentOut:
    e = repo.get_equipment(session, tenant_id, equipment_id)
    if e is None:
        raise NotFoundError("Equipment not found")
    for field in (
        "name",
        "system_id",
        "category",
        "spec",
        "model",
        "brand",
        "unit",
        "quantity",
        "status",
        "remark",
    ):
        value = getattr(payload, field)
        if value is not None:
            setattr(e, field, value)
    e.updated_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="equipment.update",
        resource_type="equipment",
        resource_id=e.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"code": e.code},
    )
    out = _equipment_out(e)
    session.commit()
    return out


def import_equipment(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    rows: list[EquipmentImportRow],
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> EquipmentImportResult:
    _ensure_project(session, tenant_id, project_id)
    # Resolve system codes up-front (single query per distinct code, before commit).
    system_codes = {r.system_code for r in rows if r.system_code}
    systems = {
        code: repo.system_by_code(session, tenant_id, project_id, code)
        for code in system_codes
    }
    existing = {
        e.code for e in repo.list_equipment(session, tenant_id, project_id, system_id=None,
                                             status=None, query=None, offset=0, limit=100000)[0]
    }
    errors: list[str] = []
    created: list[Equipment] = []
    for index, row in enumerate(rows, start=1):
        if row.code in existing:
            errors.append(f"row {index}: code {row.code} already exists")
            continue
        if row.system_code and systems.get(row.system_code) is None:
            errors.append(f"row {index}: system {row.system_code} not found")
            continue
        system_obj = systems.get(row.system_code) if row.system_code else None
        system_id = system_obj.id if system_obj is not None else None
        created.append(
            Equipment(
                tenant_id=tenant_id,
                project_id=project_id,
                system_id=system_id,
                code=row.code,
                name=row.name,
                category=row.category,
                spec=row.spec,
                model=row.model,
                brand=row.brand,
                unit=row.unit,
                quantity=row.quantity,
                status="planned",
                creator_user_id=actor_user_id,
            )
        )
        existing.add(row.code)
    if errors:
        # Partial-failure policy: reject the whole batch, persist nothing.
        session.rollback()
        return EquipmentImportResult(imported=0, errors=errors)
    session.add_all(created)
    session.flush()
    record_audit(
        session,
        tenant_id=tenant_id,
        action="equipment.import",
        resource_type="equipment",
        resource_id=project_id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "count": len(created)},
    )
    session.commit()
    return EquipmentImportResult(imported=len(created), errors=[])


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
) -> tuple[list[PointOut], int]:
    _ensure_project(session, tenant_id, project_id)
    rows, total = repo.list_points(
        session,
        tenant_id,
        project_id,
        system_id=system_id,
        status=status,
        query=query,
        offset=offset,
        limit=limit,
    )
    return [_point_out(row) for row in rows], total


def get_point(session: Session, tenant_id: uuid.UUID, point_id: uuid.UUID) -> PointOut:
    p = repo.get_point(session, tenant_id, point_id)
    if p is None:
        raise NotFoundError("Point not found")
    return _point_out(p)


def create_point(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: PointCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> PointOut:
    _ensure_project(session, tenant_id, project_id)
    p = LocationPoint(
        tenant_id=tenant_id,
        project_id=project_id,
        system_id=payload.system_id,
        code=payload.code,
        name=payload.name,
        floor=payload.floor,
        area=payload.area,
        room=payload.room,
        location=payload.location,
        status=payload.status,
        remark=payload.remark,
    )
    session.add(p)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            "Point code already exists in this project", code="point_code_exists"
        ) from exc
    out = _point_out(p)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="equipment.point.create",
        resource_type="location_point",
        resource_id=p.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "code": payload.code},
    )
    session.commit()
    return out


def update_point(
    session: Session,
    tenant_id: uuid.UUID,
    point_id: uuid.UUID,
    payload: PointUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> PointOut:
    p = repo.get_point(session, tenant_id, point_id)
    if p is None:
        raise NotFoundError("Point not found")
    for field in ("name", "system_id", "floor", "area", "room", "location", "status", "remark"):
        value = getattr(payload, field)
        if value is not None:
            setattr(p, field, value)
    p.updated_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="equipment.point.update",
        resource_type="location_point",
        resource_id=p.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"code": p.code, "status": p.status},
    )
    out = _point_out(p)
    session.commit()
    return out


def import_points(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    rows: list[PointImportRow],
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> PointImportResult:
    _ensure_project(session, tenant_id, project_id)
    system_codes = {r.system_code for r in rows if r.system_code}
    systems = {
        code: repo.system_by_code(session, tenant_id, project_id, code)
        for code in system_codes
    }
    existing = {
        p.code for p in repo.list_points(session, tenant_id, project_id, system_id=None,
                                         status=None, query=None, offset=0, limit=100000)[0]
    }
    errors: list[str] = []
    created: list[LocationPoint] = []
    for index, row in enumerate(rows, start=1):
        if row.code in existing:
            errors.append(f"row {index}: code {row.code} already exists")
            continue
        if row.system_code and systems.get(row.system_code) is None:
            errors.append(f"row {index}: system {row.system_code} not found")
            continue
        system_obj = systems.get(row.system_code) if row.system_code else None
        system_id = system_obj.id if system_obj is not None else None
        created.append(
            LocationPoint(
                tenant_id=tenant_id,
                project_id=project_id,
                system_id=system_id,
                code=row.code,
                name=row.name,
                floor=row.floor,
                area=row.area,
                room=row.room,
                location=row.location,
                status="open",
            )
        )
        existing.add(row.code)
    if errors:
        session.rollback()
        return PointImportResult(imported=0, errors=errors)
    session.add_all(created)
    session.flush()
    record_audit(
        session,
        tenant_id=tenant_id,
        action="equipment.point.import",
        resource_type="location_point",
        resource_id=project_id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "count": len(created)},
    )
    session.commit()
    return PointImportResult(imported=len(created), errors=[])


# --- Binding -----------------------------------------------------------------

def list_bindings(
    session: Session, tenant_id: uuid.UUID, equipment_id: uuid.UUID
) -> list[BindingOut]:
    if repo.get_equipment(session, tenant_id, equipment_id) is None:
        raise NotFoundError("Equipment not found")
    return [_binding_out(b) for b in repo.list_bindings(session, tenant_id, equipment_id)]


def add_binding(
    session: Session,
    tenant_id: uuid.UUID,
    equipment_id: uuid.UUID,
    payload: BindingCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> BindingOut:
    equipment = repo.get_equipment(session, tenant_id, equipment_id)
    if equipment is None:
        raise NotFoundError("Equipment not found")
    if payload.equipment_id != equipment_id:
        raise ValidationError("equipment_id mismatch")
    point = repo.get_point(session, tenant_id, payload.point_id)
    if point is None:
        raise NotFoundError("Point not found")
    if point.project_id != equipment.project_id:
        raise ValidationError("Point belongs to a different project")
    if repo.get_binding(session, tenant_id, equipment_id, payload.point_id) is not None:
        raise ConflictError("Equipment already bound to this point", code="binding_exists")
    binding = EquipmentPointBinding(
        tenant_id=tenant_id,
        equipment_id=equipment_id,
        point_id=payload.point_id,
        quantity=payload.quantity,
    )
    session.add(binding)
    session.flush()
    out = _binding_out(binding)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="equipment.binding.create",
        resource_type="equipment_point_binding",
        resource_id=binding.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"equipment_id": str(equipment_id), "point_id": str(payload.point_id)},
    )
    session.commit()
    return out


def remove_binding(
    session: Session,
    tenant_id: uuid.UUID,
    binding_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> None:
    binding = repo.get_binding_by_id(session, tenant_id, binding_id)
    if binding is None:
        raise NotFoundError("Binding not found")
    record_audit(
        session,
        tenant_id=tenant_id,
        action="equipment.binding.delete",
        resource_type="equipment_point_binding",
        resource_id=binding.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"equipment_id": str(binding.equipment_id), "point_id": str(binding.point_id)},
    )
    session.delete(binding)
    session.commit()


# --- Construction records ----------------------------------------------------

def list_records(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    point_id: uuid.UUID | None,
    equipment_id: uuid.UUID | None,
    offset: int,
    limit: int,
) -> tuple[list[ConstructionRecordOut], int]:
    _ensure_project(session, tenant_id, project_id)
    rows, total = repo.list_records(
        session,
        tenant_id,
        project_id,
        point_id=point_id,
        equipment_id=equipment_id,
        offset=offset,
        limit=limit,
    )
    return [_record_out(row) for row in rows], total


def create_record(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: ConstructionRecordCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ConstructionRecordOut:
    _ensure_project(session, tenant_id, project_id)
    if payload.point_id is not None:
        point = repo.get_point(session, tenant_id, payload.point_id)
        if point is None or point.project_id != project_id:
            raise ValidationError("Point not found in this project")
    if payload.equipment_id is not None:
        equipment = repo.get_equipment(session, tenant_id, payload.equipment_id)
        if equipment is None or equipment.project_id != project_id:
            raise ValidationError("Equipment not found in this project")
    record = ConstructionRecord(
        tenant_id=tenant_id,
        project_id=project_id,
        point_id=payload.point_id,
        equipment_id=payload.equipment_id,
        task_id=payload.task_id,
        record_type=payload.record_type,
        content=payload.content,
        progress=payload.progress,
        status="recorded",
        recorded_by=actor_user_id,
    )
    session.add(record)
    session.flush()
    out = _record_out(record)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="construction.record.create",
        resource_type="construction_record",
        resource_id=record.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "record_type": payload.record_type},
    )
    session.commit()
    return out


def update_record(
    session: Session,
    tenant_id: uuid.UUID,
    record_id: uuid.UUID,
    payload: ConstructionRecordUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ConstructionRecordOut:
    record = repo.get_record(session, tenant_id, record_id)
    if record is None:
        raise NotFoundError("Construction record not found")
    for field in ("content", "record_type", "progress", "status"):
        value = getattr(payload, field)
        if value is not None:
            setattr(record, field, value)
    record.updated_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="construction.record.update",
        resource_type="construction_record",
        resource_id=record.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"status": record.status},
    )
    out = _record_out(record)
    session.commit()
    return out
