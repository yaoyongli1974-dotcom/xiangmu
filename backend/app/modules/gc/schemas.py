"""GC admin payloads (HTTP surface over the lifecycle service)."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field


class GcScanRequest(BaseModel):
    grace_days: Annotated[int, Field(ge=0, le=3650)] = 7
    project_id: str | None = None


class GcBatchRequest(BaseModel):
    limit: Annotated[int, Field(ge=1, le=200)] = 50


class GcCancelRequest(BaseModel):
    reason: Annotated[str, Field(min_length=2, max_length=500)]


class GcJobOut(BaseModel):
    job_id: str
    file_object_id: str
    status: str
    eligible_at: str
    stored_key: str | None = None
    would_delete: bool | None = None


class ReconcileRequest(BaseModel):
    repair: bool = False
    allow_orphan_delete: bool = False
    stale_tmp_seconds: Annotated[float | None, Field(ge=0, le=86400 * 30)] = 3600.0
