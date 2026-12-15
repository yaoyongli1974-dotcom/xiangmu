"""Equipment ledger, location points, bindings and construction records."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Equipment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "equipment"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "code", name="uq_equipment_proj_code"),
        UniqueConstraint("id", "tenant_id", name="uq_equipment_id_tenant"),
        UniqueConstraint("id", "project_id", "tenant_id", name="uq_equipment_id_project_tenant"),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_equipment_project_tenant",
        ),
        ForeignKeyConstraint(
            ["system_id", "project_id", "tenant_id"],
            [
                "engineering_systems.id",
                "engineering_systems.project_id",
                "engineering_systems.tenant_id",
            ],
            name="fk_equipment_system_project_tenant",
        ),
        ForeignKeyConstraint(
            ["model_id", "project_id", "tenant_id"],
            ["equipment_models.id", "equipment_models.project_id", "equipment_models.tenant_id"],
            name="fk_equipment_model_project_tenant",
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
    model_id: Mapped[uuid.UUID | None] = mapped_column(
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
        UniqueConstraint(
            "id", "project_id", "tenant_id", name="uq_location_points_id_project_tenant"
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_location_points_project_tenant",
        ),
        ForeignKeyConstraint(
            ["system_id", "project_id", "tenant_id"],
            [
                "engineering_systems.id",
                "engineering_systems.project_id",
                "engineering_systems.tenant_id",
            ],
            name="fk_location_points_system_project_tenant",
        ),
        ForeignKeyConstraint(
            ["location_id", "project_id", "tenant_id"],
            ["locations.id", "locations.project_id", "locations.tenant_id"],
            name="fk_location_points_location_project_tenant",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    system_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    location_id: Mapped[uuid.UUID | None] = mapped_column(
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
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_equipment_point_bindings_project_tenant",
        ),
        ForeignKeyConstraint(
            ["equipment_id", "project_id", "tenant_id"],
            ["equipment.id", "equipment.project_id", "equipment.tenant_id"],
            name="fk_equipment_point_bindings_equipment_project_tenant",
        ),
        ForeignKeyConstraint(
            ["point_id", "project_id", "tenant_id"],
            ["location_points.id", "location_points.project_id", "location_points.tenant_id"],
            name="fk_equipment_point_bindings_point_project_tenant",
        ),
        CheckConstraint("quantity >= 0", name="equipment_point_bindings_quantity_non_negative"),
        Index(
            "ix_equipment_point_bindings_project_tenant", "project_id", "tenant_id"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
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
        UniqueConstraint(
            "id", "project_id", "tenant_id", name="uq_construction_records_id_project_tenant"
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_construction_records_project_tenant",
        ),
        ForeignKeyConstraint(
            ["point_id", "project_id", "tenant_id"],
            ["location_points.id", "location_points.project_id", "location_points.tenant_id"],
            name="fk_construction_records_point_project_tenant",
        ),
        ForeignKeyConstraint(
            ["equipment_id", "project_id", "tenant_id"],
            ["equipment.id", "equipment.project_id", "equipment.tenant_id"],
            name="fk_construction_records_equipment_project_tenant",
        ),
        ForeignKeyConstraint(
            ["task_id", "project_id", "tenant_id"],
            ["project_tasks.id", "project_tasks.project_id", "project_tasks.tenant_id"],
            name="fk_construction_records_task_project_tenant",
        ),
        CheckConstraint(
            "progress >= 0 AND progress <= 100", name="construction_records_progress_range"
        ),
        CheckConstraint(
            "status IN ('recorded','in_progress','completed','cancelled',"
            "'draft','submitted','confirmed','rejected')",
            name="construction_records_status_valid",
        ),
        CheckConstraint(
            "(status <> 'submitted' OR submitted_at IS NOT NULL)"
            " AND (status <> 'confirmed'"
            " OR (reviewed_by_user_id IS NOT NULL AND reviewed_at IS NOT NULL))"
            " AND (status <> 'draft' OR submitted_at IS NULL)",
            name="construction_records_status_timestamp",
        ),
        UniqueConstraint(
            "tenant_id", "project_id", "record_code",
            name="uq_construction_records_proj_record_code",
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
    record_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    record_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    record_type: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="install"
    )
    content: Mapped[str] = mapped_column(String(2000), nullable=False)
    construction_location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    work_quantity: Mapped[Decimal | None] = mapped_column(Numeric(18, 3), nullable=True)
    quantity_unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    personnel_summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    equipment_summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    weather: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    progress: Mapped[int] = mapped_column(nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="recorded")
    submitted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    version: Mapped[int] = mapped_column(nullable=False, server_default="1")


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


class EquipmentModel(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Project-scoped *definition* of a product (GAP-060-002).

    Distinct from :class:`Equipment`, which records one on-site instance that
    may reference a model through ``model_id``. The legacy free-text
    ``model`` / ``brand`` / ``spec`` columns on ``equipment`` are kept for
    compatibility; ``model_id`` is the structured link and is optional.
    """

    __tablename__ = "equipment_models"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "project_id", "code", name="uq_equipment_models_proj_code"
        ),
        UniqueConstraint("id", "tenant_id", name="uq_equipment_models_id_tenant"),
        UniqueConstraint(
            "id", "project_id", "tenant_id", name="uq_equipment_models_id_project_tenant"
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_equipment_models_project_tenant",
        ),
        CheckConstraint(
            "status IN ('active','archived')", name="equipment_models_status_valid"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    manufacturer: Mapped[str | None] = mapped_column(String(200), nullable=True)
    model_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    category: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="equipment"
    )
    spec: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    interfaces: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    capabilities: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    spec_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="active"
    )
    remark: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    creator_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class Location(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Project location hierarchy (GAP-060-003): building / floor / area / room.

    A materialised-path tree (``path`` = parent path + ``/`` + code), the same
    shape as ``engineering_systems``, so subtree queries stay a single LIKE
    instead of a recursive walk. ``location_points.location_id`` points here;
    the legacy free-text ``floor``/``area``/``room``/``location`` columns are
    kept for compatibility.
    """

    __tablename__ = "locations"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "project_id", "path", name="uq_locations_proj_path"
        ),
        UniqueConstraint(
            "tenant_id", "project_id", "code", name="uq_locations_proj_code"
        ),
        UniqueConstraint("id", "tenant_id", name="uq_locations_id_tenant"),
        UniqueConstraint(
            "id", "project_id", "tenant_id", name="uq_locations_id_project_tenant"
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_locations_project_tenant",
        ),
        ForeignKeyConstraint(
            ["parent_id", "project_id", "tenant_id"],
            ["locations.id", "locations.project_id", "locations.tenant_id"],
            name="fk_locations_parent_project_tenant",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "parent_id IS NULL OR parent_id <> id", name="locations_no_self_parent"
        ),
        CheckConstraint(
            "location_type IN ('building','floor','area','room',"
            "'equipment_room','outdoor','other')",
            name="locations_location_type_valid",
        ),
        CheckConstraint(
            "status IN ('active','archived')", name="locations_status_valid"
        ),
        CheckConstraint("sort_no >= 0", name="locations_sort_no_non_negative"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    location_type: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="room"
    )
    path: Mapped[str] = mapped_column(String(1000), nullable=False)
    sort_no: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="active"
    )
    remark: Mapped[str | None] = mapped_column(String(1000), nullable=True)
