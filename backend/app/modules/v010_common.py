"""Shared helpers for the v0.10.0 enterprise cost domains."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import ForeignKey, ForeignKeyConstraint, select
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.tenant_dependencies import Principal
from app.modules.audit.service import record_audit
from app.modules.cost.models import CostCategory
from app.modules.project.models import Project

ZERO = Decimal("0.00")
TWOPLACES = Decimal("0.01")
FOURPLACES = Decimal("0.0001")
SIXPLACES = Decimal("0.000001")


def q2(value: Decimal) -> Decimal:
    return Decimal(value).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def q4(value: Decimal) -> Decimal:
    return Decimal(value).quantize(FOURPLACES, rounding=ROUND_HALF_UP)


def q6(value: Decimal) -> Decimal:
    return Decimal(value).quantize(SIXPLACES, rounding=ROUND_HALF_UP)


def gen_no(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12].upper()}"


class TenantScoped:
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )


class ProjectScoped(TenantScoped):
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)


def tenant_project_fk(name: str) -> Any:
    return ForeignKeyConstraint(
        ["project_id", "tenant_id"],
        ["projects.id", "projects.tenant_id"],
        name=name,
    )


def ensure_project(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> Project:
    project = session.execute(
        select(Project).where(
            Project.id == project_id,
            Project.tenant_id == tenant_id,
            Project.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if project is None:
        raise NotFoundError("Project not found")
    return project


def ensure_partner(
    session: Session, tenant_id: uuid.UUID, partner_id: uuid.UUID, categories: tuple[str, ...]
) -> Any:
    from app.modules.partners.models import BusinessPartner

    partner = session.execute(
        select(BusinessPartner).where(
            BusinessPartner.id == partner_id,
            BusinessPartner.tenant_id == tenant_id,
        )
    ).scalar_one_or_none()
    if partner is None:
        raise NotFoundError("Business partner not found")
    if partner.status != "active":
        raise ValidationError("Business partner is disabled", code="partner_disabled")
    if not partner.partner_category:
        raise ValidationError("Business partner category is required")
    return partner


def category_by_code(session: Session, tenant_id: uuid.UUID, code: str) -> CostCategory:
    from app.modules.cost.service import ensure_default_categories

    ensure_default_categories(session, tenant_id)
    category = session.execute(
        select(CostCategory).where(
            CostCategory.tenant_id == tenant_id,
            CostCategory.code == code,
        )
    ).scalar_one_or_none()
    if category is None:
        raise NotFoundError("Cost category not found")
    return category


def ensure_category(session: Session, tenant_id: uuid.UUID, category_id: uuid.UUID) -> CostCategory:
    category = session.execute(
        select(CostCategory).where(
            CostCategory.id == category_id,
            CostCategory.tenant_id == tenant_id,
        )
    ).scalar_one_or_none()
    if category is None:
        raise NotFoundError("Cost category not found")
    return category


def audit(
    session: Session,
    principal: Principal,
    action: str,
    resource_type: str,
    resource_id: uuid.UUID,
    metadata: dict[str, Any] | None = None,
    reason: str | None = None,
    result: str = "success",
) -> None:
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        result=result,
        reason=reason,
        metadata=metadata or {},
    )


def forbid_self_review(submitted_by: uuid.UUID | None, actor_user_id: uuid.UUID) -> None:
    if submitted_by is not None and submitted_by == actor_user_id:
        raise ConflictError("Creator cannot review their own submission", code="self_approval_forbidden")


def fingerprint(payload: dict[str, Any]) -> str:
    def _norm(value: Any) -> Any:
        if isinstance(value, Decimal):
            return str(q2(value))
        if isinstance(value, (date, uuid.UUID)):
            return str(value)
        if isinstance(value, list):
            return [_norm(v) for v in value]
        if isinstance(value, dict):
            return {k: _norm(v) for k, v in sorted(value.items())}
        return value

    raw = json.dumps(_norm(payload), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def to_decimal(value: Any, field: str, places: int = 2) -> Decimal:
    try:
        dec = Decimal(str(value))
    except Exception as exc:  # noqa: BLE001
        raise ValidationError(f"{field} must be a decimal number", code="invalid_decimal") from exc
    if places == 2:
        return q2(dec)
    if places == 4:
        return q4(dec)
    return q6(dec)


def positive(value: Decimal, field: str) -> Decimal:
    if value <= 0:
        raise ValidationError(f"{field} must be positive", code="non_positive")
    return value


def non_negative(value: Decimal, field: str) -> Decimal:
    if value < 0:
        raise ValidationError(f"{field} must be non-negative", code="negative_value")
    return value


def check_idempotency(
    session: Session,
    model: Any,
    *,
    tenant_id: uuid.UUID,
    idempotency_key: str | None,
    request_payload: dict[str, Any] | None,
    resource_label: str,
) -> Any | None:
    """Return existing row for an identical idempotent replay, or raise 409.

    Returns ``None`` when no prior row exists. The caller must still handle the
    concurrent-insert race (unique constraint) at commit/flush.
    """
    if not idempotency_key:
        return None
    existing = session.execute(
        select(model).where(
            model.tenant_id == tenant_id,
            model.idempotency_key == idempotency_key,
        )
    ).scalar_one_or_none()
    if existing is None:
        return None
    expected = fingerprint(request_payload or {})
    stored = getattr(existing, "request_fingerprint", None)
    if stored is not None and stored != expected:
        raise ConflictError(
            f"Idempotency key reused with a different payload for {resource_label}",
            code="idempotency_key_conflict",
        )
    return existing
