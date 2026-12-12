"""Organization tree models."""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, ForeignKeyConstraint, String, UniqueConstraint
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
