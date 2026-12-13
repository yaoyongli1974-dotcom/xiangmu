"""Project, lifecycle, participant and milestone schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

ProjectStatus = Literal[
    "draft", "planned", "active", "suspended", "completed", "archived", "cancelled"
]

PROJECT_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"planned", "cancelled"},
    "planned": {"active", "cancelled"},
    "active": {"suspended", "completed"},
    "suspended": {"active", "cancelled"},
    "completed": {"archived"},
    "archived": set(),
    "cancelled": set(),
}


def can_transition(from_status: str, to_status: str) -> bool:
    return to_status in PROJECT_TRANSITIONS.get(from_status, set())


class ProjectCreate(BaseModel):
    code: Annotated[
        str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    ]
    project_no: Annotated[str | None, Field(max_length=64)] = None
    name: Annotated[str, Field(min_length=1, max_length=200)]
    project_type: Annotated[str | None, Field(max_length=64)] = None
    engineering_category: Annotated[str | None, Field(max_length=64)] = None
    construction_unit: Annotated[str | None, Field(max_length=200)] = None
    design_unit: Annotated[str | None, Field(max_length=200)] = None
    supervision_unit: Annotated[str | None, Field(max_length=200)] = None
    general_contractor: Annotated[str | None, Field(max_length=200)] = None
    project_manager_id: uuid.UUID | None = None
    address: Annotated[str | None, Field(max_length=500)] = None
    contract_amount: Decimal | None = Field(default=None, ge=0)
    planned_start_date: date | None = None
    planned_end_date: date | None = None
    actual_start_date: date | None = None
    actual_end_date: date | None = None
    description: Annotated[str | None, Field(max_length=2000)] = None

    @model_validator(mode="after")
    def _dates_consistent(self) -> ProjectCreate:
        if (
            self.planned_start_date
            and self.planned_end_date
            and self.planned_start_date > self.planned_end_date
        ):
            raise ValueError("planned_start_date must not be after planned_end_date")
        return self


class ProjectUpdate(BaseModel):
    project_no: Annotated[str | None, Field(max_length=64)] = None
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    project_type: Annotated[str | None, Field(max_length=64)] = None
    engineering_category: Annotated[str | None, Field(max_length=64)] = None
    construction_unit: Annotated[str | None, Field(max_length=200)] = None
    design_unit: Annotated[str | None, Field(max_length=200)] = None
    supervision_unit: Annotated[str | None, Field(max_length=200)] = None
    general_contractor: Annotated[str | None, Field(max_length=200)] = None
    project_manager_id: uuid.UUID | None = None
    address: Annotated[str | None, Field(max_length=500)] = None
    contract_amount: Decimal | None = Field(default=None, ge=0)
    planned_start_date: date | None = None
    planned_end_date: date | None = None
    actual_start_date: date | None = None
    actual_end_date: date | None = None
    description: Annotated[str | None, Field(max_length=2000)] = None


class ProjectOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    code: str
    project_no: str | None = None
    name: str
    status: str
    project_type: str | None = None
    engineering_category: str | None = None
    construction_unit: str | None = None
    design_unit: str | None = None
    supervision_unit: str | None = None
    general_contractor: str | None = None
    project_manager_id: uuid.UUID | None = None
    address: str | None = None
    contract_amount: Decimal | None = None
    start_date: date | None = None
    end_date: date | None = None
    planned_start_date: date | None = None
    planned_end_date: date | None = None
    actual_start_date: date | None = None
    actual_end_date: date | None = None
    description: str | None = None
    creator_user_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class ProjectTransitionRequest(BaseModel):
    to_status: ProjectStatus
    reason: Annotated[str | None, Field(max_length=1000)] = None


class ProjectStatusHistoryOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    from_status: str | None
    to_status: str
    reason: str | None
    actor_user_id: uuid.UUID | None
    created_at: datetime


class ProjectParticipantAdd(BaseModel):
    user_id: uuid.UUID | None = None
    role: Literal[
        "manager", "tech", "construction", "safety", "quality", "document", "member", "viewer"
    ] = "member"
    external_company: Annotated[str | None, Field(max_length=200)] = None
    external_contact: Annotated[str | None, Field(max_length=200)] = None

    @model_validator(mode="after")
    def _identity_required(self) -> ProjectParticipantAdd:
        if self.user_id is None and not (self.external_company and self.external_contact):
            raise ValueError("participant needs a user_id or an external identity")
        return self


class ProjectParticipantOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    user_id: uuid.UUID | None
    role: str
    external_company: str | None
    external_contact: str | None
    status: str
    joined_at: datetime | None
    left_at: datetime | None


class MilestoneCreate(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=64)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    description: Annotated[str | None, Field(max_length=1000)] = None
    target_date: date | None = None
    sort_no: int = 0


class MilestoneUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    description: Annotated[str | None, Field(max_length=1000)] = None
    target_date: date | None = None
    actual_date: date | None = None
    progress: Annotated[int | None, Field(ge=0, le=100)] = None
    sort_no: int | None = None


class MilestoneOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    code: str
    name: str
    description: str | None
    target_date: date | None
    actual_date: date | None
    progress: int
    status: str
    sort_no: int
    creator_user_id: uuid.UUID | None


class ProjectMemberAdd(BaseModel):
    user_id: uuid.UUID
    role_codes: list[str] = Field(default_factory=list)


class ProjectMemberOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    status: str
    roles: list[str]
    created_at: datetime
