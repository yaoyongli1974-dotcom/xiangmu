"""Document metadata schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class FileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID | None
    uploaded_by: uuid.UUID
    original_name: str
    content_type: str
    size_bytes: int
    sha256: str
    storage_backend: str
    status: str = "active"
    reference_count: int = 0
    created_at: datetime
