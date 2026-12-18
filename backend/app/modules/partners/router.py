from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.core.pagination import Page, PageParams, build_page, pagination_params
from app.core.tenant_dependencies import TenantAccess, tenant_access
from app.modules.partners import service
from app.modules.partners.schemas import PartnerCreate, PartnerOut, PartnerUpdate

router = APIRouter(tags=["partners"])


@router.get("/business-partners", response_model=Page[PartnerOut])
def list_partners(
    access: TenantAccess = Depends(tenant_access("partners.read")),
    params: PageParams = Depends(pagination_params),
    category: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    keyword: str | None = Query(default=None, max_length=200),
) -> Page[PartnerOut]:
    items, total = service.list_partners(
        access.session, access.principal, params, category=category, status_filter=status_filter, keyword=keyword
    )
    return build_page(items, total, params)


@router.post("/business-partners", response_model=PartnerOut, status_code=status.HTTP_201_CREATED)
def create_partner(
    payload: PartnerCreate,
    access: TenantAccess = Depends(tenant_access("partners.manage")),
) -> PartnerOut:
    return service.create_partner(access.session, access.principal, payload)


@router.get("/business-partners/{partner_id}", response_model=PartnerOut)
def get_partner(
    partner_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("partners.read")),
) -> PartnerOut:
    return service.get_partner(access.session, access.principal, partner_id)


@router.patch("/business-partners/{partner_id}", response_model=PartnerOut)
def update_partner(
    partner_id: uuid.UUID,
    payload: PartnerUpdate,
    access: TenantAccess = Depends(tenant_access("partners.manage")),
) -> PartnerOut:
    return service.update_partner(access.session, access.principal, partner_id, payload)
