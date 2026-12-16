"""Business evidence attachment schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

EntityType = Literal[
    "project",
    "construction_task",
    "construction_record",
    "quality_issue",
    "issue_rectification",
    "issue_reinspection",
    "commissioning_task",
    "commissioning_item",
    "acceptance",
]
EvidenceKind = Literal[
    "site_photo",
    "before_photo",
    "after_photo",
    "reinspection_photo",
    "acceptance_doc",
    "other",
]


class AttachmentCreate(BaseModel):
    entity_type: EntityType
    entity_id: uuid.UUID
    file_id: uuid.UUID
    evidence_kind: EvidenceKind = "other"
    note: Annotated[str | None, Field(max_length=500)] = None


class AttachmentOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    entity_type: str
    entity_id: uuid.UUID
    file_id: uuid.UUID
    evidence_kind: str
    note: str | None
    uploaded_by_user_id: uuid.UUID | None
    created_at: datetime
    file_name: str
    content_type: str
    size_bytes: int
    file_status: str = "active"
    file_accessible: bool = True
