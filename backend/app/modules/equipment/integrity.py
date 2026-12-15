"""Cross-project / cross-tenant association integrity guards (v0.3.1).

Every engineering object that stores a foreign reference (``system_id`` on
equipment/points, ``point_id``/``equipment_id``/``task_id`` on construction
records) must point at an object that belongs to the *same tenant and project*.
The DB now enforces project consistency through composite FKs (migration 0010),
and these helpers provide stable, client-safe business errors before the DB is
hit so malformed input produces a clear message rather than an IntegrityError.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ValidationError
from app.modules.engineering.models import EngineeringSystem
from app.modules.equipment.models import EquipmentModel, Location
from app.modules.tasks.models import ProjectTask


def ensure_system_in_project(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    system_id: uuid.UUID | None,
) -> None:
    """Reject a ``system_id`` that is null-safe but not in this tenant+project.

    ``None`` is allowed (unbound). An explicit id must reference a non-deleted
    engineering system that belongs to the same tenant AND the same project.
    """
    if system_id is None:
        return
    system = session.execute(
        select(EngineeringSystem.project_id).where(
            EngineeringSystem.id == system_id,
            EngineeringSystem.tenant_id == tenant_id,
            EngineeringSystem.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if system is None:
        raise ValidationError(
            "Engineering system not found in this tenant",
            code="system_not_found",
            details={"system_id": str(system_id)},
        )
    if system != project_id:
        raise ValidationError(
            "Engineering system belongs to a different project",
            code="system_project_mismatch",
            details={"system_id": str(system_id), "project_id": str(project_id)},
        )


def ensure_task_in_project(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    task_id: uuid.UUID | None,
) -> None:
    """Reject a ``task_id`` that is not in this tenant+project."""
    if task_id is None:
        return
    task_project = session.execute(
        select(ProjectTask.project_id).where(
            ProjectTask.id == task_id,
            ProjectTask.tenant_id == tenant_id,
        )
    ).scalar_one_or_none()
    if task_project is None:
        raise ValidationError(
            "Task not found in this tenant",
            code="task_not_found",
            details={"task_id": str(task_id)},
        )
    if task_project != project_id:
        raise ValidationError(
            "Task belongs to a different project",
            code="task_project_mismatch",
            details={"task_id": str(task_id), "project_id": str(project_id)},
        )


def ensure_model_in_project(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    model_id: uuid.UUID | None,
) -> None:
    """Reject a ``model_id`` that is null-safe but not in this tenant+project.

    ``None`` is allowed (unlinked). An explicit id must reference a non-deleted
    equipment model that belongs to the same tenant AND the same project.
    """
    if model_id is None:
        return
    model_project = session.execute(
        select(EquipmentModel.project_id).where(
            EquipmentModel.id == model_id,
            EquipmentModel.tenant_id == tenant_id,
            EquipmentModel.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if model_project is None:
        raise ValidationError(
            "Equipment model not found in this tenant",
            code="model_not_found",
            details={"model_id": str(model_id)},
        )
    if model_project != project_id:
        raise ValidationError(
            "Equipment model belongs to a different project",
            code="model_project_mismatch",
            details={"model_id": str(model_id), "project_id": str(project_id)},
        )


def ensure_location_in_project(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    location_id: uuid.UUID | None,
) -> None:
    """Reject a ``location_id`` that is null-safe but not in this tenant+project.

    ``None`` is allowed (unbound). An explicit id must reference a non-deleted
    location node that belongs to the same tenant AND the same project.
    """
    if location_id is None:
        return
    location_project = session.execute(
        select(Location.project_id).where(
            Location.id == location_id,
            Location.tenant_id == tenant_id,
            Location.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if location_project is None:
        raise ValidationError(
            "Location not found in this tenant",
            code="location_not_found",
            details={"location_id": str(location_id)},
        )
    if location_project != project_id:
        raise ValidationError(
            "Location belongs to a different project",
            code="location_project_mismatch",
            details={"location_id": str(location_id), "project_id": str(project_id)},
        )
