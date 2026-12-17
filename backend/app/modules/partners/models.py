"""Unified business partner master data (suppliers, subcontractors, labor)."""

from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.v010_common import TenantScoped


class BusinessPartner(UUIDPrimaryKeyMixin, TenantScoped, TimestampMixin, Base):
    __tablename__ = "business_partners"
    __table_args__ = (
        UniqueConstraint("tenant_id", "partner_no", name="uq_business_partners_no"),
        UniqueConstraint("id", "tenant_id", name="uq_business_partners_id_tenant"),
        CheckConstraint(
            "partner_category IN ('supplier','subcontractor','labor','other')",
            name="partner_category_valid",
        ),
        CheckConstraint("status IN ('active','disabled')", name="status_valid"),
    )

    partner_no: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    partner_category: Mapped[str] = mapped_column(String(32), nullable=False)
    credit_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    contact_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    address: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    remark: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
