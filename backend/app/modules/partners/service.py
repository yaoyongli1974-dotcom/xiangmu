from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.core.pagination import PageParams
from app.core.tenant_dependencies import Principal
from app.modules.partners.models import BusinessPartner
from app.modules.partners.schemas import PartnerCreate, PartnerOut, PartnerUpdate
from app.modules.v010_common import audit


def _get(session: Session, tenant_id: uuid.UUID, partner_id: uuid.UUID) -> BusinessPartner:
    row = session.execute(
        select(BusinessPartner).where(
            BusinessPartner.id == partner_id, BusinessPartner.tenant_id == tenant_id
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Business partner not found")
    return row


def list_partners(
    session: Session,
    principal: Principal,
    params: PageParams,
    *,
    category: str | None = None,
    status_filter: str | None = None,
    keyword: str | None = None,
) -> tuple[list[PartnerOut], int]:
    stmt = select(BusinessPartner).where(BusinessPartner.tenant_id == principal.tenant_id)
    if category:
        stmt = stmt.where(BusinessPartner.partner_category == category)
    if status_filter:
        stmt = stmt.where(BusinessPartner.status == status_filter)
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(or_(BusinessPartner.name.ilike(like), BusinessPartner.partner_no.ilike(like)))
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = (
        session.execute(
            stmt.order_by(BusinessPartner.created_at.desc()).offset(params.offset).limit(params.limit)
        )
        .scalars()
        .all()
    )
    return [PartnerOut.model_validate(r) for r in rows], int(total)


def get_partner(session: Session, principal: Principal, partner_id: uuid.UUID) -> PartnerOut:
    return PartnerOut.model_validate(_get(session, principal.tenant_id, partner_id))


def create_partner(session: Session, principal: Principal, payload: PartnerCreate) -> PartnerOut:
    exists = session.execute(
        select(BusinessPartner.id).where(
            BusinessPartner.tenant_id == principal.tenant_id,
            BusinessPartner.partner_no == payload.partner_no,
        )
    ).scalar_one_or_none()
    if exists is not None:
        raise ConflictError("Partner number already exists", code="partner_no_exists")
    row = BusinessPartner(
        tenant_id=principal.tenant_id,
        created_by=principal.user_id,
        **payload.model_dump(),
    )
    session.add(row)
    session.flush()
    audit(session, principal, "partner.created", "business_partner", row.id, {"partner_no": row.partner_no, "category": row.partner_category})
    out = PartnerOut.model_validate(row)
    session.commit()
    return out


def update_partner(
    session: Session, principal: Principal, partner_id: uuid.UUID, payload: PartnerUpdate
) -> PartnerOut:
    row = _get(session, principal.tenant_id, partner_id)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(row, k, v)
    audit(session, principal, "partner.updated", "business_partner", row.id, {"fields": sorted(payload.model_dump(exclude_unset=True).keys())})
    session.flush()
    out = PartnerOut.model_validate(row)
    session.commit()
    return out
