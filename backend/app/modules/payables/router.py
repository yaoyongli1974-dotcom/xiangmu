from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Header, Query, status

from app.core.pagination import Page, PageParams, build_page, pagination_params
from app.core.tenant_dependencies import TenantAccess
from app.modules.payables import service
from app.modules.payables.schemas import (
    AgingOut,
    ApplicationCreate,
    ApplicationOut,
    PayableDetailOut,
    PayableOut,
    PayableSummaryOut,
    PaymentCreate,
    PaymentOut,
    ReversalCreate,
    ReversalOut,
    ReviewRequest,
)
from app.modules.v010_scope import project_data_access

router = APIRouter(tags=["payables"])


@router.get("/projects/{project_id}/payables", response_model=Page[PayableOut])
def list_payables(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_data_access("payables.read")),
    params: PageParams = Depends(pagination_params),
    status_filter: str | None = Query(default=None, alias="status"),
    counterparty_id: uuid.UUID | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=200),
) -> Page[PayableOut]:
    items, total = service.list_payables(access.session, access.principal.tenant_id, project_id, params, status_filter=status_filter, counterparty_id=counterparty_id, keyword=keyword)
    return build_page(items, total, params)


@router.get("/projects/{project_id}/payables/summary", response_model=PayableSummaryOut)
def payable_summary(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("payables.read"))) -> PayableSummaryOut:
    return service.summary(access.session, access.principal.tenant_id, project_id)


@router.get("/projects/{project_id}/payables/aging", response_model=AgingOut)
def payable_aging(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("payables.read")), as_of: date | None = Query(default=None)) -> AgingOut:
    return service.aging(access.session, access.principal.tenant_id, project_id, as_of=as_of)


@router.get("/projects/{project_id}/payables/{payable_id}", response_model=PayableDetailOut)
def get_payable(project_id: uuid.UUID, payable_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("payables.read"))) -> PayableDetailOut:
    return service.get_payable(access.session, access.principal.tenant_id, project_id, payable_id)


@router.post("/projects/{project_id}/payables/{payable_id}/cancel", response_model=PayableDetailOut)
def cancel_payable(project_id: uuid.UUID, payable_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("payables.manage"))) -> PayableDetailOut:
    return service.cancel_payable(access.session, access.principal, project_id, payable_id)


@router.get("/projects/{project_id}/payment-applications", response_model=Page[ApplicationOut])
def list_applications(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_data_access("payables.read")),
    params: PageParams = Depends(pagination_params),
    status_filter: str | None = Query(default=None, alias="status"),
    counterparty_id: uuid.UUID | None = Query(default=None),
) -> Page[ApplicationOut]:
    items, total = service.list_applications(access.session, access.principal.tenant_id, project_id, params, status_filter=status_filter, counterparty_id=counterparty_id)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/payment-applications", response_model=ApplicationOut, status_code=status.HTTP_201_CREATED)
def create_application(
    project_id: uuid.UUID,
    payload: ApplicationCreate,
    access: TenantAccess = Depends(project_data_access("payables.manage")),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
) -> ApplicationOut:
    return service.create_application(access.session, access.principal, project_id, payload, idempotency_key=idempotency_key)


@router.get("/projects/{project_id}/payment-applications/{app_id}", response_model=ApplicationOut)
def get_application(project_id: uuid.UUID, app_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("payables.read"))) -> ApplicationOut:
    return service.get_application(access.session, access.principal.tenant_id, project_id, app_id)


@router.post("/projects/{project_id}/payment-applications/{app_id}/submit", response_model=ApplicationOut)
def submit_application(project_id: uuid.UUID, app_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("payables.submit"))) -> ApplicationOut:
    return service.submit_application(access.session, access.principal, project_id, app_id)


@router.post("/projects/{project_id}/payment-applications/{app_id}/review", response_model=ApplicationOut)
def review_application(project_id: uuid.UUID, app_id: uuid.UUID, payload: ReviewRequest, access: TenantAccess = Depends(project_data_access("payables.review"))) -> ApplicationOut:
    return service.review_application(access.session, access.principal, project_id, app_id, payload)


@router.post("/projects/{project_id}/payment-applications/{app_id}/cancel", response_model=ApplicationOut)
def cancel_application(project_id: uuid.UUID, app_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("payables.manage"))) -> ApplicationOut:
    return service.cancel_application(access.session, access.principal, project_id, app_id)


@router.get("/projects/{project_id}/supplier-payments", response_model=Page[PaymentOut])
def list_payments(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("payables.read")), params: PageParams = Depends(pagination_params)) -> Page[PaymentOut]:
    items, total = service.list_payments(access.session, access.principal.tenant_id, project_id, params)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/supplier-payments", response_model=PaymentOut, status_code=status.HTTP_201_CREATED)
def register_payment(
    project_id: uuid.UUID,
    payload: PaymentCreate,
    access: TenantAccess = Depends(project_data_access("payables.pay")),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
) -> PaymentOut:
    return service.register_payment(access.session, access.principal, project_id, payload, idempotency_key=idempotency_key)


@router.get("/projects/{project_id}/supplier-payments/{payment_id}", response_model=PaymentOut)
def get_payment(project_id: uuid.UUID, payment_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("payables.read"))) -> PaymentOut:
    return service.get_payment(access.session, access.principal.tenant_id, project_id, payment_id)


@router.get("/projects/{project_id}/payment-reversals", response_model=Page[ReversalOut])
def list_reversals(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("payables.read")), params: PageParams = Depends(pagination_params)) -> Page[ReversalOut]:
    items, total = service.list_reversals(access.session, access.principal.tenant_id, project_id, params)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/payment-reversals", response_model=ReversalOut, status_code=status.HTTP_201_CREATED)
def create_reversal(
    project_id: uuid.UUID,
    payload: ReversalCreate,
    access: TenantAccess = Depends(project_data_access("payables.reverse")),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
) -> ReversalOut:
    return service.create_reversal(access.session, access.principal, project_id, payload, idempotency_key=idempotency_key)
