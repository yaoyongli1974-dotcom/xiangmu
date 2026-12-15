"""Engineering system tree models (weak-current specialty systems per project)."""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, ForeignKeyConstraint, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin


class EngineeringSystem(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """A configurable engineering system node (e.g. 综合布线/安防/楼宇自控)."""

    __tablename__ = "engineering_systems"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "project_id", "path", name="uq_engineering_systems_proj_path"
        ),
        UniqueConstraint(
            "tenant_id", "project_id", "code", name="uq_engineering_systems_proj_code"
        ),
        UniqueConstraint("id", "tenant_id", name="uq_engineering_systems_id_tenant"),
        UniqueConstraint(
            "id", "project_id", "tenant_id", name="uq_engineering_systems_id_project_tenant"
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_engineering_systems_project_tenant",
        ),
        ForeignKeyConstraint(
            ["parent_id", "tenant_id"],
            ["engineering_systems.id", "engineering_systems.tenant_id"],
            name="fk_engineering_systems_parent_tenant",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    path: Mapped[str] = mapped_column(String(1000), nullable=False)
    sort_no: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="active")
