"""Equipment, point, binding and construction record service (audited).

v0.3.1 hardening:
- Cross-project / cross-tenant association validation on every write path
  (service + DB composite FKs both enforce it).
- Status changes go through an explicit state machine
  (``transition_*``) with a row lock, same-transaction status history, and audit.
- Bulk import is provider-atomic (all-or-nothing), capped, deduped, and
  race-safe via DB unique constraints + IntegrityError handling.
- Update audits record accurate before/after changed-field diffs.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit_context import current_audit_context
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.modules.audit.diff import build_diff
from app.modules.audit.service import record_audit
from app.modules.equipment import repository as repo
from app.modules.equipment.integrity import (
    ensure_system_in_project,
    ensure_task_in_project,
)
from app.modules.equipment.models import (
    ConstructionRecord,
    EngineeringStatusHistory,
    Equipment,
    EquipmentPointBinding,
    LocationPoint,
)
from app.modules.equipment.schemas import (
    CONSTRUCTION_RECORD_TRANSITIONS,
    EQUIPMENT_TRANSITIONS,
    POINT_TRANSITIONS,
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
    ImportRowError,
    PointCreate,
    PointImportResult,
    PointImportRow,
    PointOut,
    PointUpdate,
    StatusTransitionRequest,
    StatusTransitionResult,
    can_transition,
)
from app.modules.project import repository as project_repo

# Hard cap on rows accepted in a single bulk-import request. Guards memory and
# transaction size; the whole batch is rejected if exceeded.
MAX_IMPORT_ROWS = 1000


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
        record_code=r.record_code,
        record_date=r.record_date,
        record_type=r.record_type,
        content=r.content,
        construction_location=r.construction_location,
        work_quantity=r.work_quantity,
        quantity_unit=r.quantity_unit,
        personnel_summary=r.personnel_summary,
        equipment_summary=r.equipment_summary,
        weather=r.weather,
        notes=r.notes,
        progress=r.progress,
        status=r.status,
        submitted_by_user_id=r.submitted_by_user_id,
        submitted_at=r.submitted_at,
        reviewed_by_user_id=r.reviewed_by_user_id,
        reviewed_at=r.reviewed_at,
        recorded_by=r.recorded_by,
        recorded_at=r.recorded_at,
        version=r.version,
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


def _ensure_project(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> None:
    if project_repo.get_project(session, tenant_id, project_id) is None:
        raise NotFoundError("Project not found")


def _snapshot(obj: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    return {field: getattr(obj, field) for field in fields}


# --- Status state machine (shared engine) ------------------------------------

def _apply_transition(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    object_type: str,
    object_id: uuid.UUID,
    current_status: str,
    payload: StatusTransitionRequest,
    matrix: dict[str, set[str]],
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> StatusTransitionResult:
    """Validate + record a single legal transition (caller holds the row lock)."""
    if payload.to_status == current_status:
        raise ConflictError(
            "Object is already in that status", code="status_noop"
        )
    if not can_transition(matrix, current_status, payload.to_status):
        raise ValidationError(
            f"Illegal transition from {current_status} to {payload.to_status}",
            code="illegal_transition",
            details={"from": current_status, "to": payload.to_status},
        )
    request_id = current_audit_context().request_id
    session.add(
        EngineeringStatusHistory(
            tenant_id=tenant_id,
            project_id=project_id,
            object_type=object_type,
            object_id=object_id,
            from_status=current_status,
            to_status=payload.to_status,
            reason=payload.reason,
            actor_user_id=actor_user_id,
            request_id=request_id,
        )
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action=f"{object_type}.status.change",
        resource_type=object_type,
        resource_id=object_id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        reason=payload.reason,
        metadata={
            "from": current_status,
            "to": payload.to_status,
            "reason": payload.reason,
        },
    )
    return StatusTransitionResult(
        object_type=object_type,  # type: ignore[arg-type]
        object_id=object_id,
        from_status=current_status,
        to_status=payload.to_status,
        status=payload.to_status,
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
    ensure_system_in_project(session, tenant_id, project_id, payload.system_id)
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
        status="planned",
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
        metadata={"project_id": str(project_id), "code": payload.code, "status": "planned"},
    )
    session.commit()
    return out


_EQUIPMENT_UPDATE_FIELDS = (
    "name", "system_id", "category", "spec", "model", "brand", "unit", "quantity", "remark",
)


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
    # Only explicitly-set fields are changed; an explicit system_id (even null
    # via exclude_unset=True semantics) is re-validated for project ownership.
    set_fields = payload.model_fields_set
    if "system_id" in set_fields:
        ensure_system_in_project(session, tenant_id, e.project_id, payload.system_id)
    before = _snapshot(e, _EQUIPMENT_UPDATE_FIELDS)
    for field in _EQUIPMENT_UPDATE_FIELDS:
        if field not in set_fields:
            continue
        setattr(e, field, getattr(payload, field))
    after = _snapshot(e, _EQUIPMENT_UPDATE_FIELDS)
    changed, before_diff, after_diff = build_diff(before, after)
    e.updated_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="equipment.update",
        resource_type="equipment",
        resource_id=e.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "code": e.code,
            "changed_fields": changed,
            "before": before_diff,
            "after": after_diff,
        },
    )
    out = _equipment_out(e)
    session.commit()
    return out


def transition_equipment(
    session: Session,
    tenant_id: uuid.UUID,
    equipment_id: uuid.UUID,
    payload: StatusTransitionRequest,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> StatusTransitionResult:
    e = repo.get_equipment_for_update(session, tenant_id, equipment_id)
    if e is None:
        raise NotFoundError("Equipment not found")
    result = _apply_transition(
        session,
        tenant_id=tenant_id,
        project_id=e.project_id,
        object_type="equipment",
        object_id=e.id,
        current_status=e.status,
        payload=payload,
        matrix=EQUIPMENT_TRANSITIONS,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
    )
    e.status = payload.to_status
    e.updated_at = datetime.now(UTC)
    session.commit()
    return result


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
    batch_id = uuid.uuid4()
    errors, details = _validate_import_codes(rows)
    if len(rows) > MAX_IMPORT_ROWS:
        errors.append(f"too many rows: {len(rows)} > {MAX_IMPORT_ROWS}")
        details.append(
            ImportRowError(
                row=0,
                type="too_many_rows",
                message=f"Batch of {len(rows)} exceeds the {MAX_IMPORT_ROWS}-row limit",
            )
        )
    if errors:
        return EquipmentImportResult(
            imported=0, errors=errors, failed=len(rows), rolled_back=True,
            batch_id=batch_id, error_details=details,
        )

    codes = {row.code for row in rows}
    system_codes = {row.system_code for row in rows if row.system_code}
    systems = {
        code: repo.system_by_code(session, tenant_id, project_id, code)
        for code in system_codes
    }
    existing = repo.existing_equipment_codes(session, tenant_id, project_id, codes)
    for index, row in enumerate(rows, start=1):
        if row.code in existing:
            errors.append(f"row {index}: code {row.code} already exists")
            details.append(
                ImportRowError(
                    row=index, field="code", type="duplicate_existing",
                    message=f"Code {row.code} already exists in this project",
                )
            )
        if row.system_code and systems.get(row.system_code) is None:
            errors.append(f"row {index}: system {row.system_code} not found")
            details.append(
                ImportRowError(
                    row=index, field="system_code", type="invalid_reference",
                    message=f"Engineering system {row.system_code} not found in this project",
                )
            )
    if errors:
        return EquipmentImportResult(
            imported=0, errors=errors, failed=len(rows), rolled_back=True,
            batch_id=batch_id, error_details=details,
        )

    created: list[Equipment] = []
    for row in rows:
        system_obj = systems.get(row.system_code) if row.system_code else None
        created.append(
            Equipment(
                tenant_id=tenant_id,
                project_id=project_id,
                system_id=system_obj.id if system_obj is not None else None,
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
    session.add_all(created)
    try:
        session.flush()
    except IntegrityError as exc:
        # Race: another request inserted one of these codes between our check and
        # our insert. Unique constraint (DB) is the final authority -> full rollback.
        session.rollback()
        record_audit(
            session,
            tenant_id=tenant_id,
            action="equipment.import",
            resource_type="equipment",
            resource_id=project_id,
            actor_user_id=actor_user_id,
            actor_membership_id=actor_membership_id,
            result="failure",
            metadata={
                "project_id": str(project_id),
                "batch_id": str(batch_id),
                "row_count": len(rows),
                "imported": 0,
                "rolled_back": True,
                "reason": "duplicate_code_conflict",
            },
        )
        session.commit()
        raise ConflictError(
            "One or more equipment codes were created concurrently; batch rolled back",
            code="equipment_import_conflict",
        ) from exc
    record_audit(
        session,
        tenant_id=tenant_id,
        action="equipment.import",
        resource_type="equipment",
        resource_id=project_id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "project_id": str(project_id),
            "batch_id": str(batch_id),
            "row_count": len(rows),
            "imported": len(created),
            "rolled_back": False,
        },
    )
    session.commit()
    return EquipmentImportResult(
        imported=len(created), errors=[], failed=0, rolled_back=False, batch_id=batch_id
    )


def _validate_import_codes(rows: list[Any]) -> tuple[list[str], list[ImportRowError]]:
    """Detect duplicate codes within the batch itself (row-level diagnostics)."""
    errors: list[str] = []
    details: list[ImportRowError] = []
    seen: dict[str, int] = {}
    for index, row in enumerate(rows, start=1):
        first = seen.get(row.code)
        if first is not None:
            errors.append(f"row {index}: duplicate code {row.code} in batch (first at row {first})")
            details.append(
                ImportRowError(
                    row=index, field="code", type="duplicate_in_batch",
                    message=f"Code {row.code} duplicates row {first} in this batch",
                )
            )
        else:
            seen[row.code] = index
    return errors, details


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
    ensure_system_in_project(session, tenant_id, project_id, payload.system_id)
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
        status="open",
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
        metadata={"project_id": str(project_id), "code": payload.code, "status": "open"},
    )
    session.commit()
    return out


_POINT_UPDATE_FIELDS = ("name", "system_id", "floor", "area", "room", "location", "remark")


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
    set_fields = payload.model_fields_set
    if "system_id" in set_fields:
        ensure_system_in_project(session, tenant_id, p.project_id, payload.system_id)
    before = _snapshot(p, _POINT_UPDATE_FIELDS)
    for field in _POINT_UPDATE_FIELDS:
        if field not in set_fields:
            continue
        setattr(p, field, getattr(payload, field))
    after = _snapshot(p, _POINT_UPDATE_FIELDS)
    changed, before_diff, after_diff = build_diff(before, after)
    p.updated_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="equipment.point.update",
        resource_type="location_point",
        resource_id=p.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "code": p.code,
            "changed_fields": changed,
            "before": before_diff,
            "after": after_diff,
        },
    )
    out = _point_out(p)
    session.commit()
    return out


def transition_point(
    session: Session,
    tenant_id: uuid.UUID,
    point_id: uuid.UUID,
    payload: StatusTransitionRequest,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> StatusTransitionResult:
    p = repo.get_point_for_update(session, tenant_id, point_id)
    if p is None:
        raise NotFoundError("Point not found")
    result = _apply_transition(
        session,
        tenant_id=tenant_id,
        project_id=p.project_id,
        object_type="point",
        object_id=p.id,
        current_status=p.status,
        payload=payload,
        matrix=POINT_TRANSITIONS,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
    )
    p.status = payload.to_status
    p.updated_at = datetime.now(UTC)
    session.commit()
    return result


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
    batch_id = uuid.uuid4()
    errors, details = _validate_import_codes(rows)
    if len(rows) > MAX_IMPORT_ROWS:
        errors.append(f"too many rows: {len(rows)} > {MAX_IMPORT_ROWS}")
        details.append(
            ImportRowError(
                row=0,
                type="too_many_rows",
                message=f"Batch of {len(rows)} exceeds the {MAX_IMPORT_ROWS}-row limit",
            )
        )
    if errors:
        return PointImportResult(
            imported=0, errors=errors, failed=len(rows), rolled_back=True,
            batch_id=batch_id, error_details=details,
        )

    codes = {row.code for row in rows}
    system_codes = {row.system_code for row in rows if row.system_code}
    systems = {
        code: repo.system_by_code(session, tenant_id, project_id, code)
        for code in system_codes
    }
    existing = repo.existing_point_codes(session, tenant_id, project_id, codes)
    for index, row in enumerate(rows, start=1):
        if row.code in existing:
            errors.append(f"row {index}: code {row.code} already exists")
            details.append(
                ImportRowError(
                    row=index, field="code", type="duplicate_existing",
                    message=f"Code {row.code} already exists in this project",
                )
            )
        if row.system_code and systems.get(row.system_code) is None:
            errors.append(f"row {index}: system {row.system_code} not found")
            details.append(
                ImportRowError(
                    row=index, field="system_code", type="invalid_reference",
                    message=f"Engineering system {row.system_code} not found in this project",
                )
            )
    if errors:
        return PointImportResult(
            imported=0, errors=errors, failed=len(rows), rolled_back=True,
            batch_id=batch_id, error_details=details,
        )

    created: list[LocationPoint] = []
    for row in rows:
        system_obj = systems.get(row.system_code) if row.system_code else None
        created.append(
            LocationPoint(
                tenant_id=tenant_id,
                project_id=project_id,
                system_id=system_obj.id if system_obj is not None else None,
                code=row.code,
                name=row.name,
                floor=row.floor,
                area=row.area,
                room=row.room,
                location=row.location,
                status="open",
            )
        )
    session.add_all(created)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        record_audit(
            session,
            tenant_id=tenant_id,
            action="equipment.point.import",
            resource_type="location_point",
            resource_id=project_id,
            actor_user_id=actor_user_id,
            actor_membership_id=actor_membership_id,
            result="failure",
            metadata={
                "project_id": str(project_id),
                "batch_id": str(batch_id),
                "row_count": len(rows),
                "imported": 0,
                "rolled_back": True,
                "reason": "duplicate_code_conflict",
            },
        )
        session.commit()
        raise ConflictError(
            "One or more point codes were created concurrently; batch rolled back",
            code="point_import_conflict",
        ) from exc
    record_audit(
        session,
        tenant_id=tenant_id,
        action="equipment.point.import",
        resource_type="location_point",
        resource_id=project_id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "project_id": str(project_id),
            "batch_id": str(batch_id),
            "row_count": len(rows),
            "imported": len(created),
            "rolled_back": False,
        },
    )
    session.commit()
    return PointImportResult(
        imported=len(created), errors=[], failed=0, rolled_back=False, batch_id=batch_id
    )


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
        raise ValidationError(
            "Point belongs to a different project", code="point_project_mismatch"
        )
    if repo.get_binding(session, tenant_id, equipment_id, payload.point_id) is not None:
        raise ConflictError("Equipment already bound to this point", code="binding_exists")
    binding = EquipmentPointBinding(
        tenant_id=tenant_id,
        project_id=equipment.project_id,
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
    task_id: uuid.UUID | None = None,
    status: str | None = None,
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
        task_id=task_id,
        status=status,
        offset=offset,
        limit=limit,
    )
    return [_record_out(row) for row in rows], total


_RECORD_UPDATE_FIELDS = (
    "content",
    "record_type",
    "progress",
    "record_date",
    "construction_location",
    "work_quantity",
    "quantity_unit",
    "personnel_summary",
    "equipment_summary",
    "weather",
    "notes",
)

# Statuses in which content may still be edited by an author.
_RECORD_EDITABLE_STATUSES = {"recorded", "in_progress", "draft", "rejected"}


def create_record(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: ConstructionRecordCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
    as_draft: bool = False,
) -> ConstructionRecordOut:
    _ensure_project(session, tenant_id, project_id)
    if payload.point_id is not None:
        point = repo.get_point(session, tenant_id, payload.point_id)
        if point is None or point.project_id != project_id:
            raise ValidationError(
                "Point not found in this project", code="point_project_mismatch"
            )
    if payload.equipment_id is not None:
        equipment = repo.get_equipment(session, tenant_id, payload.equipment_id)
        if equipment is None or equipment.project_id != project_id:
            raise ValidationError(
                "Equipment not found in this project", code="equipment_project_mismatch"
            )
    # Cross-project task reference is a P0 hole fixed here (and by DB FK).
    ensure_task_in_project(session, tenant_id, project_id, payload.task_id)
    initial_status = "draft" if as_draft else "recorded"
    record = ConstructionRecord(
        tenant_id=tenant_id,
        project_id=project_id,
        point_id=payload.point_id,
        equipment_id=payload.equipment_id,
        task_id=payload.task_id,
        record_code=payload.record_code,
        record_date=payload.record_date,
        record_type=payload.record_type,
        content=payload.content,
        construction_location=payload.construction_location,
        work_quantity=payload.work_quantity,
        quantity_unit=payload.quantity_unit,
        personnel_summary=payload.personnel_summary,
        equipment_summary=payload.equipment_summary,
        weather=payload.weather,
        notes=payload.notes,
        progress=payload.progress,
        status=initial_status,
        recorded_by=actor_user_id,
    )
    session.add(record)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            "Record code already exists in this project", code="record_code_exists"
        ) from exc
    out = _record_out(record)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="construction.record.create",
        resource_type="construction_record",
        resource_id=record.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "project_id": str(project_id),
            "record_type": payload.record_type,
            "status": initial_status,
        },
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
    record = repo.get_record_for_update(session, tenant_id, record_id)
    if record is None:
        raise NotFoundError("Construction record not found")
    if payload.version is not None and payload.version != record.version:
        raise ConflictError(
            "Construction record has been modified by another request",
            code="record_version_conflict",
        )
    if record.status not in _RECORD_EDITABLE_STATUSES:
        raise ValidationError(
            "Construction record is locked in its current status",
            code="record_not_editable",
            details={"status": record.status},
        )
    before = _snapshot(record, _RECORD_UPDATE_FIELDS)
    for field in _RECORD_UPDATE_FIELDS:
        if field not in payload.model_fields_set:
            continue
        setattr(record, field, getattr(payload, field))
    after = _snapshot(record, _RECORD_UPDATE_FIELDS)
    changed, before_diff, after_diff = build_diff(before, after)
    record.updated_at = datetime.now(UTC)
    record.version += 1
    record_audit(
        session,
        tenant_id=tenant_id,
        action="construction.record.update",
        resource_type="construction_record",
        resource_id=record.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "changed_fields": changed,
            "before": before_diff,
            "after": after_diff,
        },
    )
    out = _record_out(record)
    session.commit()
    return out


def transition_record(
    session: Session,
    tenant_id: uuid.UUID,
    record_id: uuid.UUID,
    payload: StatusTransitionRequest,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> StatusTransitionResult:
    record = repo.get_record_for_update(session, tenant_id, record_id)
    if record is None:
        raise NotFoundError("Construction record not found")
    result = _apply_transition(
        session,
        tenant_id=tenant_id,
        project_id=record.project_id,
        object_type="construction_record",
        object_id=record.id,
        current_status=record.status,
        payload=payload,
        matrix=CONSTRUCTION_RECORD_TRANSITIONS,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
    )
    record.status = payload.to_status
    if payload.to_status == "completed":
        record.progress = 100
    elif payload.to_status == "rejected":
        # A rejected record is returned for revision; keep it editable again.
        record.submitted_at = None
    record.updated_at = datetime.now(UTC)
    record.version += 1
    session.commit()
    return result


def submit_record(
    session: Session,
    tenant_id: uuid.UUID,
    record_id: uuid.UUID,
    *,
    reason: str | None,
    version: int | None,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ConstructionRecordOut:
    """Move a draft/rejected construction record to ``submitted`` (validated)."""
    record = repo.get_record_for_update(session, tenant_id, record_id)
    if record is None:
        raise NotFoundError("Construction record not found")
    if version is not None and version != record.version:
        raise ConflictError(
            "Construction record has been modified by another request",
            code="record_version_conflict",
        )
    if record.status not in ("draft", "rejected", "recorded", "in_progress"):
        raise ValidationError(
            "Only draft, rejected or legacy in-progress records can be submitted",
            code="record_not_submittable",
            details={"status": record.status},
        )
    missing = [
        field
        for field in ("record_code", "record_date", "content")
        if getattr(record, field) in (None, "")
    ]
    if missing:
        raise ValidationError(
            "Construction record is missing required fields",
            code="record_incomplete",
            details={"missing_fields": missing},
        )
    _apply_transition(
        session,
        tenant_id=tenant_id,
        project_id=record.project_id,
        object_type="construction_record",
        object_id=record.id,
        current_status=record.status,
        payload=StatusTransitionRequest(to_status="submitted", reason=reason),
        matrix=CONSTRUCTION_RECORD_TRANSITIONS,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
    )
    record.status = "submitted"
    record.submitted_by_user_id = actor_user_id
    record.submitted_at = datetime.now(UTC)
    record.updated_at = datetime.now(UTC)
    record.version += 1
    session.commit()
    return _record_out(record)


def confirm_record(
    session: Session,
    tenant_id: uuid.UUID,
    record_id: uuid.UUID,
    *,
    reason: str | None,
    version: int | None,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
    allow_self_review: bool = False,
) -> ConstructionRecordOut:
    """Confirm a submitted construction record (reviewer != submitter)."""
    record = repo.get_record_for_update(session, tenant_id, record_id)
    if record is None:
        raise NotFoundError("Construction record not found")
    if version is not None and version != record.version:
        raise ConflictError(
            "Construction record has been modified by another request",
            code="record_version_conflict",
        )
    if record.status != "submitted":
        raise ValidationError(
            "Only submitted records can be confirmed",
            code="record_not_confirmable",
            details={"status": record.status},
        )
    if (
        not allow_self_review
        and record.submitted_by_user_id is not None
        and record.submitted_by_user_id == actor_user_id
    ):
        raise ValidationError(
            "A record cannot be confirmed by its submitter",
            code="record_self_review_forbidden",
        )
    _apply_transition(
        session,
        tenant_id=tenant_id,
        project_id=record.project_id,
        object_type="construction_record",
        object_id=record.id,
        current_status=record.status,
        payload=StatusTransitionRequest(to_status="confirmed", reason=reason),
        matrix=CONSTRUCTION_RECORD_TRANSITIONS,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
    )
    record.status = "confirmed"
    record.reviewed_by_user_id = actor_user_id
    record.reviewed_at = datetime.now(UTC)
    record.updated_at = datetime.now(UTC)
    record.version += 1
    session.commit()
    return _record_out(record)


def reject_record(
    session: Session,
    tenant_id: uuid.UUID,
    record_id: uuid.UUID,
    *,
    reason: str,
    version: int | None,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ConstructionRecordOut:
    """Reject a submitted construction record with a mandatory reason."""
    record = repo.get_record_for_update(session, tenant_id, record_id)
    if record is None:
        raise NotFoundError("Construction record not found")
    if version is not None and version != record.version:
        raise ConflictError(
            "Construction record has been modified by another request",
            code="record_version_conflict",
        )
    if record.status != "submitted":
        raise ValidationError(
            "Only submitted records can be rejected",
            code="record_not_rejectable",
            details={"status": record.status},
        )
    if not reason.strip():
        raise ValidationError(
            "A rejection reason is required", code="record_reject_reason_required"
        )
    _apply_transition(
        session,
        tenant_id=tenant_id,
        project_id=record.project_id,
        object_type="construction_record",
        object_id=record.id,
        current_status=record.status,
        payload=StatusTransitionRequest(to_status="rejected", reason=reason),
        matrix=CONSTRUCTION_RECORD_TRANSITIONS,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
    )
    record.status = "rejected"
    record.reviewed_by_user_id = actor_user_id
    record.reviewed_at = datetime.now(UTC)
    # submitted_at marks the current review round only; a rejected record has no
    # open round, so clear it (P2-04 semantics).
    record.submitted_at = None
    record.updated_at = datetime.now(UTC)
    record.version += 1
    session.commit()
    return _record_out(record)
