"""Equipment, point, binding and construction record schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field

CODE_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.-]*$"

EquipmentCategory = Literal[
    "material", "equipment", "main_material", "auxiliary", "finished"
]
EquipmentStatus = Literal["planned", "ordered", "delivered", "installed", "accepted"]
PointStatus = Literal["open", "in_progress", "installed", "tested"]
ConstructionRecordStatus = Literal["recorded", "in_progress", "completed", "cancelled"]
ConstructionRecordType = Literal["install", "positioning", "wiring", "test"]

# --- Status transition matrices (single source of truth, v0.3.1) -------------
#
# These tables are the canonical definition of which lifecycle transitions are
# legal for engineering objects. Every status change must flow through the
# domain service, which reads these tables. They only ever *add* the explicit
# forward paths that the v0.3.0 free-form ``status`` PATCH already allowed, so
# no historical transition becomes impossible; the PATCH bypass is removed.

EQUIPMENT_TRANSITIONS: dict[str, set[str]] = {
    "planned": {"ordered", "delivered", "installed", "accepted"},
    "ordered": {"delivered", "installed", "accepted"},
    "delivered": {"installed", "accepted"},
    "installed": {"accepted"},
    "accepted": set(),
}

POINT_TRANSITIONS: dict[str, set[str]] = {
    "open": {"in_progress", "installed", "tested"},
    "in_progress": {"installed", "tested"},
    "installed": {"tested"},
    "tested": set(),
}

CONSTRUCTION_RECORD_TRANSITIONS: dict[str, set[str]] = {
    "recorded": {"in_progress", "completed", "cancelled"},
    "in_progress": {"completed", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}


def can_transition(matrix: dict[str, set[str]], from_status: str, to_status: str) -> bool:
    return to_status in matrix.get(from_status, set())


# --- Equipment ---------------------------------------------------------------

class EquipmentCreate(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=64, pattern=CODE_PATTERN)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    system_id: uuid.UUID | None = None
    category: EquipmentCategory = "equipment"
    spec: Annotated[str | None, Field(max_length=200)] = None
    model: Annotated[str | None, Field(max_length=200)] = None
    brand: Annotated[str | None, Field(max_length=200)] = None
    unit: Annotated[str | None, Field(max_length=32)] = None
    quantity: Decimal = Field(default=Decimal("0"), ge=0)
    remark: Annotated[str | None, Field(max_length=1000)] = None


class EquipmentUpdate(BaseModel):
    # ``status`` is intentionally absent: status changes must go through the
    # dedicated ``POST /equipment/{id}/transitions`` state-machine endpoint.
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    system_id: uuid.UUID | None = None
    category: EquipmentCategory | None = None
    spec: Annotated[str | None, Field(max_length=200)] = None
    model: Annotated[str | None, Field(max_length=200)] = None
    brand: Annotated[str | None, Field(max_length=200)] = None
    unit: Annotated[str | None, Field(max_length=32)] = None
    quantity: Decimal | None = Field(default=None, ge=0)
    remark: Annotated[str | None, Field(max_length=1000)] = None


class EquipmentOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    system_id: uuid.UUID | None
    code: str
    name: str
    category: str
    spec: str | None
    model: str | None
    brand: str | None
    unit: str | None
    quantity: Decimal
    status: str
    remark: str | None
    creator_user_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class EquipmentImportRow(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=64, pattern=CODE_PATTERN)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    system_code: Annotated[str | None, Field(max_length=64)] = None
    category: EquipmentCategory = "equipment"
    spec: Annotated[str | None, Field(max_length=200)] = None
    model: Annotated[str | None, Field(max_length=200)] = None
    brand: Annotated[str | None, Field(max_length=200)] = None
    unit: Annotated[str | None, Field(max_length=32)] = None
    quantity: Decimal = Field(default=Decimal("0"), ge=0)


class EquipmentImportResult(BaseModel):
    imported: int
    errors: list[str]
    # v0.3.1 additive, backward-compatible diagnostics. ``imported`` stays the
    # count of persisted rows; ``errors`` stays the human-readable list that
    # existing clients parse; ``error_details`` adds structured row/field/type.
    failed: int = 0
    rolled_back: bool = False
    batch_id: uuid.UUID | None = None
    error_details: list[ImportRowError] = Field(default_factory=list)


# --- LocationPoint -----------------------------------------------------------

class PointCreate(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=64, pattern=CODE_PATTERN)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    system_id: uuid.UUID | None = None
    floor: Annotated[str | None, Field(max_length=64)] = None
    area: Annotated[str | None, Field(max_length=64)] = None
    room: Annotated[str | None, Field(max_length=64)] = None
    location: Annotated[str | None, Field(max_length=200)] = None
    remark: Annotated[str | None, Field(max_length=1000)] = None


class PointUpdate(BaseModel):
    # ``status`` removed for the same reason as ``EquipmentUpdate.status``.
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    system_id: uuid.UUID | None = None
    floor: Annotated[str | None, Field(max_length=64)] = None
    area: Annotated[str | None, Field(max_length=64)] = None
    room: Annotated[str | None, Field(max_length=64)] = None
    location: Annotated[str | None, Field(max_length=200)] = None
    remark: Annotated[str | None, Field(max_length=1000)] = None


class PointOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    system_id: uuid.UUID | None
    code: str
    name: str
    floor: str | None
    area: str | None
    room: str | None
    location: str | None
    status: str
    remark: str | None
    created_at: datetime
    updated_at: datetime


class PointImportRow(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=64, pattern=CODE_PATTERN)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    system_code: Annotated[str | None, Field(max_length=64)] = None
    floor: Annotated[str | None, Field(max_length=64)] = None
    area: Annotated[str | None, Field(max_length=64)] = None
    room: Annotated[str | None, Field(max_length=64)] = None
    location: Annotated[str | None, Field(max_length=200)] = None


class PointImportResult(BaseModel):
    imported: int
    errors: list[str]
    failed: int = 0
    rolled_back: bool = False
    batch_id: uuid.UUID | None = None
    error_details: list[ImportRowError] = Field(default_factory=list)


# --- Binding -----------------------------------------------------------------

class BindingCreate(BaseModel):
    equipment_id: uuid.UUID
    point_id: uuid.UUID
    quantity: Decimal = Field(default=Decimal("1"), ge=0)


class BindingOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    equipment_id: uuid.UUID
    point_id: uuid.UUID
    quantity: Decimal
    status: str
    created_at: datetime


# --- ConstructionRecord ------------------------------------------------------

class ConstructionRecordCreate(BaseModel):
    content: Annotated[str, Field(min_length=1, max_length=2000)]
    record_type: ConstructionRecordType = "install"
    point_id: uuid.UUID | None = None
    equipment_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None
    progress: Annotated[int, Field(ge=0, le=100)] = 0


class ConstructionRecordUpdate(BaseModel):
    # ``status`` removed: use ``POST /construction-records/{id}/transitions``.
    content: Annotated[str | None, Field(min_length=1, max_length=2000)] = None
    record_type: ConstructionRecordType | None = None
    progress: Annotated[int | None, Field(ge=0, le=100)] = None


class ConstructionRecordOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    point_id: uuid.UUID | None
    equipment_id: uuid.UUID | None
    task_id: uuid.UUID | None
    record_type: str
    content: str
    progress: int
    status: str
    recorded_by: uuid.UUID | None
    recorded_at: datetime
    created_at: datetime
    updated_at: datetime


# --- Status transition request/response (shared by all engineering objects) --

class StatusTransitionRequest(BaseModel):
    """Explicit transition request; ``to_status`` was previously smuggled via PATCH."""

    to_status: Annotated[str, Field(min_length=1, max_length=32)]
    reason: Annotated[str | None, Field(max_length=1000)] = None


class StatusTransitionResult(BaseModel):
    object_type: Literal["equipment", "point", "construction_record"]
    object_id: uuid.UUID
    from_status: str
    to_status: str
    status: str


class ImportRowError(BaseModel):
    """Structured, client-safe per-row import diagnostic."""

    row: int
    field: str | None = None
    type: Literal[
        "duplicate_in_batch",
        "duplicate_existing",
        "invalid_reference",
        "invalid_status",
        "invalid_value",
        "too_many_rows",
        "database_conflict",
    ]
    message: str
