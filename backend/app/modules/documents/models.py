"""File metadata model (blobs live in the storage backend, never in the DB)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin, UUIDPrimaryKeyMixin

FILE_STATUSES = ("active", "pending", "deleting", "deleted", "failed", "orphaned")

ENTITY_TYPES = (
    "project",
    "construction_task",
    "construction_record",
    "quality_issue",
    "issue_rectification",
    "issue_reinspection",
    "commissioning_task",
    "commissioning_item",
    "acceptance",
)


class FileObject(UUIDPrimaryKeyMixin, SoftDeleteMixin, Base):
    """Stored file metadata.

    Lifecycle (v0.8.0): ``status`` is explicit alongside ``deleted_at``:

    * ``pending``  — bytes written, metadata not yet committed (crash window);
    * ``active``   — committed and downloadable;
    * ``deleting`` — claimed by GC / physical reclamation in progress;
    * ``deleted``  — soft deleted by a user (``deleted_at`` set); GC eligible;
    * ``failed`` / ``orphaned`` — storage inconsistency detected by reconcile.

    ``deleted_at`` remains the authoritative business-visible deletion marker
    so all existing queries keep their semantics.
    """

    __tablename__ = "file_objects"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_file_objects_id_tenant"),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_file_objects_project_tenant",
        ),
        CheckConstraint(
            "status IN ('active','pending','deleting','deleted','failed','orphaned')",
            name="file_objects_status_valid",
        ),
        Index("ix_file_objects_tenant_status", "tenant_id", "status"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("projects.id"), nullable=True, index=True
    )
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_key: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_backend: Mapped[str] = mapped_column(String(32), nullable=False, server_default="local")
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="active")
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    deleted_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class EntityAttachment(UUIDPrimaryKeyMixin, SoftDeleteMixin, Base):
    """Links a ``file_objects`` blob to a business object as evidence.

    No binary is stored here — only the metadata link. Read access is gated by
    tenant/project/object permission via the attachments service. The composite
    FK to ``file_objects(id, tenant_id)`` prevents attaching another tenant's
    file; the project FK pins the same-project scope.
    """

    __tablename__ = "entity_attachments"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_entity_attachments_id_tenant"),
        ForeignKeyConstraint(
            ["file_id", "tenant_id"],
            ["file_objects.id", "file_objects.tenant_id"],
            name="fk_entity_attachments_file_tenant",
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_entity_attachments_project_tenant",
        ),
        CheckConstraint(
            "entity_type IN ('project','construction_task','construction_record','quality_issue',"
            "'issue_rectification','issue_reinspection','commissioning_task',"
            "'commissioning_item','acceptance')",
            name="entity_attachments_entity_type_valid",
        ),
        CheckConstraint(
            "evidence_kind IN ('site_photo','before_photo','after_photo',"
            "'reinspection_photo','acceptance_doc','other')",
            name="entity_attachments_evidence_kind_valid",
        ),
        Index(
            "uq_entity_attachments_active",
            "tenant_id",
            "entity_type",
            "entity_id",
            "file_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_entity_attachments_file_active",
            "tenant_id",
            "file_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    entity_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    file_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    evidence_kind: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="other"
    )
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    uploaded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
