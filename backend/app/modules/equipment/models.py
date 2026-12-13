"""Equipment ledger, location points, bindings and construction records."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Equipment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "equipment"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "code", name="uq_equipment_proj_code"),
        UniqueConstraint("id", "tenant_id", name="uq_equipment_id_tenant"),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_equipment_project_tenant",
        ),
        ForeignKeyConstraint(
            ["system_id", "tenant_id"],
            ["engineering_systems.id", "engineering_systems.tenant_id"],
            name="fk_equipment_system_tenant",
        ),
        CheckConstraint("quantity >= 0", name="equipment_quantity_non_negative"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    system_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="equipment"
    )
    spec: Mapped[str | None] = mapped_column(String(200), nullable=True)
    model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    brand: Mapped[str | None] = mapped_column(String(200), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 3), nullable=False, server_default="0"
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="planned")
    remark: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    creator_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class LocationPoint(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "location_points"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "code", name="uq_location_points_proj_code"),
        UniqueConstraint("id", "tenant_id", name="uq_location_points_id_tenant"),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_location_points_project_tenant",
        ),
        ForeignKeyConstraint(
            ["system_id", "tenant_id"],
            ["engineering_systems.id", "engineering_systems.tenant_id"],
            name="fk_location_points_system_tenant",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    system_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    floor: Mapped[str | None] = mapped_column(String(64), nullable=True)
    area: Mapped[str | None] = mapped_column(String(64), nullable=True)
    room: Mapped[str | None] = mapped_column(String(64), nullable=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="open")
    remark: Mapped[str | None] = mapped_column(String(1000), nullable=True)


class EquipmentPointBinding(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "equipment_point_bindings"
    __table_args__ = (
        UniqueConstraint("equipment_id", "point_id", name="uq_ep_bindings_equip_point"),
        UniqueConstraint("id", "tenant_id", name="uq_equipment_point_bindings_id_tenant"),
        ForeignKeyConstraint(
            ["equipment_id", "tenant_id"],
            ["equipment.id", "equipment.tenant_id"],
            name="fk_equipment_point_bindings_equipment_tenant",
        ),
        ForeignKeyConstraint(
            ["point_id", "tenant_id"],
            ["location_points.id", "location_points.tenant_id"],
            name="fk_equipment_point_bindings_point_tenant",
        ),
        CheckConstraint("quantity >= 0", name="equipment_point_bindings_quantity_non_negative"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    equipment_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    point_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 3), nullable=False, server_default="1"
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="active")


class ConstructionRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "construction_records"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_construction_records_id_tenant"),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_construction_records_project_tenant",
        ),
        ForeignKeyConstraint(
            ["point_id", "tenant_id"],
            ["location_points.id", "location_points.tenant_id"],
            name="fk_construction_records_point_tenant",
        ),
        ForeignKeyConstraint(
            ["equipment_id", "tenant_id"],
            ["equipment.id", "equipment.tenant_id"],
            name="fk_construction_records_equipment_tenant",
        ),
        ForeignKeyConstraint(
            ["task_id", "tenant_id"],
            ["project_tasks.id", "project_tasks.tenant_id"],
            name="fk_construction_records_task_tenant",
        ),
        CheckConstraint(
            "progress >= 0 AND progress <= 100", name="construction_records_progress_range"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    point_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    equipment_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    record_type: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="install"
    )
    content: Mapped[str] = mapped_column(String(2000), nullable=False)
    progress: Mapped[int] = mapped_column(nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="recorded")
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class EngineeringStatusHistory(UUIDPrimaryKeyMixin, Base):
    """Append-only status transition log for equipment/point/construction_record.

    One physical table keyed by a discriminated ``object_type`` column keeps the
    status history for all three engineering object kinds consistent and easy to
    query. Composite FK guarantees ``(object_id, project_id, tenant_id)`` refer to
    a real row of the same project/tenant for each type — the FK target is the
    per-table ``(id, project_id, tenant_id)`` unique key added in migration 0010.
    """

    __tablename__ = "engineering_status_history"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_engineering_status_history_id_tenant"),
        CheckConstraint(
            "object_type IN ('equipment', 'point', 'construction_record')",
            name="engineering_status_history_object_type",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    object_type: Mapped[str] = mapped_column(String(32), nullable=False)
    object_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    from_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
