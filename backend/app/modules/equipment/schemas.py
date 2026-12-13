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
ConstructionRecordType = Literal["install", "positioning", "wiring", "test"]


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
    status: EquipmentStatus = "planned"
    remark: Annotated[str | None, Field(max_length=1000)] = None


class EquipmentUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    system_id: uuid.UUID | None = None
    category: EquipmentCategory | None = None
    spec: Annotated[str | None, Field(max_length=200)] = None
    model: Annotated[str | None, Field(max_length=200)] = None
    brand: Annotated[str | None, Field(max_length=200)] = None
    unit: Annotated[str | None, Field(max_length=32)] = None
    quantity: Decimal | None = Field(default=None, ge=0)
    status: EquipmentStatus | None = None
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


# --- LocationPoint -----------------------------------------------------------

class PointCreate(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=64, pattern=CODE_PATTERN)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    system_id: uuid.UUID | None = None
    floor: Annotated[str | None, Field(max_length=64)] = None
    area: Annotated[str | None, Field(max_length=64)] = None
    room: Annotated[str | None, Field(max_length=64)] = None
    location: Annotated[str | None, Field(max_length=200)] = None
    status: PointStatus = "open"
    remark: Annotated[str | None, Field(max_length=1000)] = None


class PointUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    system_id: uuid.UUID | None = None
    floor: Annotated[str | None, Field(max_length=64)] = None
    area: Annotated[str | None, Field(max_length=64)] = None
    room: Annotated[str | None, Field(max_length=64)] = None
    location: Annotated[str | None, Field(max_length=200)] = None
    status: PointStatus | None = None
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
    content: Annotated[str | None, Field(min_length=1, max_length=2000)] = None
    record_type: ConstructionRecordType | None = None
    progress: Annotated[int | None, Field(ge=0, le=100)] = None
    status: Annotated[str | None, Field(max_length=32)] = None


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
