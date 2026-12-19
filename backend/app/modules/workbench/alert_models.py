"""v0.11.0 persistent business alert models (rules, instances, append-only events)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

NOW = text("now()")

ALERT_STATUSES = ("OPEN", "ASSIGNED", "ESCALATED", "RESOLVED", "RECOVERED", "CLOSED")
ACTIVE_STATUSES = ("OPEN", "ASSIGNED", "ESCALATED")
SEVERITIES = ("low", "medium", "high")
SCOPE_TYPES = ("project", "category", "wbs", "partner")


class BusinessAlertRule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "business_alert_rules"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_business_alert_rules_tenant_code"),
        UniqueConstraint("id", "tenant_id", name="uq_business_alert_rules_id_tenant"),
        CheckConstraint(
            "scope_type IN ('project','category','wbs','partner')", name="scope_type_valid"
        ),
        CheckConstraint("severity IN ('low','medium','high')", name="severity_valid"),
        CheckConstraint("version >= 1", name="version_positive"),
        Index("ix_business_alert_rules_code", "code"),
    )

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(16), nullable=False)
    condition_expr: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")


class BusinessAlertInstance(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "business_alert_instances"
    __table_args__ = (
        UniqueConstraint(
            "id", "tenant_id", "project_id", name="uq_business_alert_instances_id_tenant_project"
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_business_alert_instances_project_tenant",
        ),
        CheckConstraint(
            "scope_type IN ('project','category','wbs','partner')", name="scope_type_valid"
        ),
        CheckConstraint("severity IN ('low','medium','high')", name="severity_valid"),
        CheckConstraint(
            "status IN ('OPEN','ASSIGNED','ESCALATED','RESOLVED','RECOVERED','CLOSED')",
            name="status_valid",
        ),
        CheckConstraint("trigger_count >= 1", name="trigger_count_positive"),
        Index(
            "ix_business_alert_instances_tenant_project_status", "tenant_id", "project_id", "status"
        ),
        Index("ix_business_alert_instances_project_rule", "project_id", "rule_code"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    rule_code: Mapped[str] = mapped_column(String(64), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(16), nullable=False)
    scope_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="OPEN")
    trigger_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    first_triggered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=NOW
    )
    last_evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=NOW
    )
    last_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    threshold: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_triggered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    assignee_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolve_note: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    escalation_level: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class BusinessAlertEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "business_alert_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["instance_id", "tenant_id", "project_id"],
            [
                "business_alert_instances.id",
                "business_alert_instances.tenant_id",
                "business_alert_instances.project_id",
            ],
            name="fk_business_alert_events_instance_tenant_project",
        ),
        Index("ix_business_alert_events_instance_created", "instance_id", "created_at"),
        Index("ix_business_alert_events_tenant_project", "tenant_id", "project_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    instance_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    to_status: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    note: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=NOW
    )
