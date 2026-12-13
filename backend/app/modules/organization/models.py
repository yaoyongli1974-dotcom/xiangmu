"""Organization tree, department position and enterprise membership models."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Organization(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "organizations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_organizations_tenant_code"),
        UniqueConstraint("id", "tenant_id", name="uq_organizations_id_tenant"),
        UniqueConstraint("tenant_id", "path", name="uq_organizations_tenant_path"),
        ForeignKeyConstraint(
            ["parent_id", "tenant_id"],
            ["organizations.id", "organizations.tenant_id"],
            name="fk_organizations_parent_tenant",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    path: Mapped[str] = mapped_column(String(1000), nullable=False)
    node_type: Mapped[str] = mapped_column(String(32), nullable=False, server_default="department")
    sort_no: Mapped[int] = mapped_column(nullable=False, server_default="0")


class OrganizationPosition(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """A job position (岗位) that belongs to an organization/department."""

    __tablename__ = "organization_positions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "org_id", "code", name="uq_org_positions_tenant_org_code"),
        UniqueConstraint("id", "tenant_id", name="uq_org_positions_id_tenant"),
        ForeignKeyConstraint(
            ["org_id", "tenant_id"],
            ["organizations.id", "organizations.tenant_id"],
            name="fk_org_positions_org_tenant",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    org_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sort_no: Mapped[int] = mapped_column(nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="active")


class OrganizationMembership(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Enterprise membership linking a tenant user to an org unit and position.

    A user has at most one enterprise membership per tenant; disabling or
    leaving revokes the associated enterprise access immediately.
    """

    __tablename__ = "organization_memberships"
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", name="uq_org_memberships_tenant_user"),
        UniqueConstraint("id", "tenant_id", name="uq_org_memberships_id_tenant"),
        ForeignKeyConstraint(
            ["org_id", "tenant_id"],
            ["organizations.id", "organizations.tenant_id"],
            name="fk_org_memberships_org_tenant",
        ),
        ForeignKeyConstraint(
            ["position_id", "tenant_id"],
            ["organization_positions.id", "organization_positions.tenant_id"],
            name="fk_org_memberships_position_tenant",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    org_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    position_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    employee_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="active")
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
