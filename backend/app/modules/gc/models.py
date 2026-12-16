"""File garbage-collection lifecycle model.

Physical objects are reclaimed only through this state machine. Business
deletes (document delete / evidence detach) never delete storage objects
directly; they merely remove references and let GC verify eligibility.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

GC_STATUSES = (
    "candidate",
    "pending",
    "leased",
    "deleting",
    "deleted",
    "failed_retryable",
    "failed_terminal",
    "cancelled",
    "protected",
)


class FileGcJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "file_gc_jobs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "file_object_id", name="uq_file_gc_jobs_file"),
        UniqueConstraint("id", "tenant_id", name="uq_file_gc_jobs_id_tenant"),
        ForeignKeyConstraint(
            ["file_object_id", "tenant_id"],
            ["file_objects.id", "file_objects.tenant_id"],
            name="fk_file_gc_jobs_file_tenant",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('candidate','pending','leased','deleting','deleted',"
            "'failed_retryable','failed_terminal','cancelled','protected')",
            name="file_gc_jobs_status_valid",
        ),
        CheckConstraint("attempt_count >= 0", name="file_gc_jobs_attempt_non_negative"),
        Index("ix_file_gc_jobs_tenant_status", "tenant_id", "status"),
        Index("ix_file_gc_jobs_retry", "status", "next_retry_at"),
        Index("ix_file_gc_jobs_lease", "status", "lease_expires_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    file_object_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    candidate_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    eligible_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="candidate")
    attempt_count: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lease_owner: Mapped[str | None] = mapped_column(String(200), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error_summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    protected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    protected_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # created_at / updated_at supplied by TimestampMixin.
