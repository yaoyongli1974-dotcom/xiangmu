from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, status

from app.core.pagination import Page, PageParams, build_page, pagination_params
from app.core.tenant_dependencies import TenantAccess
from app.modules.procurement import service
from app.modules.procurement.schemas import (
    OrderChangeCreate,
    OrderChangeOut,
    OrderCreate,
    OrderOut,
    OrderUpdate,
    ReceiptCreate,
    ReceiptOut,
    RequestCreate,
    RequestOut,
    ReturnCreate,
    ReturnOut,
    ReviewRequest,
)
from app.modules.v010_scope import project_data_access

router = APIRouter(tags=["procurement"])


@router.get("/projects/{project_id}/procurement/requests", response_model=Page[RequestOut])
def list_requests(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("procurement.read")), params: PageParams = Depends(pagination_params), status_filter: str | None = Query(default=None, alias="status")) -> Page[RequestOut]:
    items, total = service.list_requests(access.session, access.principal.tenant_id, project_id, params, status_filter=status_filter)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/procurement/requests", response_model=RequestOut, status_code=status.HTTP_201_CREATED)
def create_request(project_id: uuid.UUID, payload: RequestCreate, access: TenantAccess = Depends(project_data_access("procurement.manage"))) -> RequestOut:
    return service.create_request(access.session, access.principal, project_id, payload)


@router.get("/projects/{project_id}/procurement/requests/{request_id}", response_model=RequestOut)
def get_request(project_id: uuid.UUID, request_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("procurement.read"))) -> RequestOut:
    return service.get_request(access.session, access.principal.tenant_id, project_id, request_id)


@router.post("/projects/{project_id}/procurement/requests/{request_id}/submit", response_model=RequestOut)
def submit_request(project_id: uuid.UUID, request_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("procurement.submit"))) -> RequestOut:
    return service.submit_request(access.session, access.principal, project_id, request_id)


@router.post("/projects/{project_id}/procurement/requests/{request_id}/review", response_model=RequestOut)
def review_request(project_id: uuid.UUID, request_id: uuid.UUID, payload: ReviewRequest, access: TenantAccess = Depends(project_data_access("procurement.review"))) -> RequestOut:
    return service.review_request(access.session, access.principal, project_id, request_id, payload)


@router.post("/projects/{project_id}/procurement/requests/{request_id}/cancel", response_model=RequestOut)
def cancel_request(project_id: uuid.UUID, request_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("procurement.manage"))) -> RequestOut:
    return service.cancel_request(access.session, access.principal, project_id, request_id)


@router.get("/projects/{project_id}/procurement/orders", response_model=Page[OrderOut])
def list_orders(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_data_access("procurement.read")),
    params: PageParams = Depends(pagination_params),
    status_filter: str | None = Query(default=None, alias="status"),
    supplier_partner_id: uuid.UUID | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=200),
) -> Page[OrderOut]:
    items, total = service.list_orders(access.session, access.principal.tenant_id, project_id, params, status_filter=status_filter, supplier_partner_id=supplier_partner_id, keyword=keyword)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/procurement/orders", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def create_order(project_id: uuid.UUID, payload: OrderCreate, access: TenantAccess = Depends(project_data_access("procurement.manage"))) -> OrderOut:
    return service.create_order(access.session, access.principal, project_id, payload)


@router.get("/projects/{project_id}/procurement/orders/{order_id}", response_model=OrderOut)
def get_order(project_id: uuid.UUID, order_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("procurement.read"))) -> OrderOut:
    return service.get_order(access.session, access.principal.tenant_id, project_id, order_id)


@router.patch("/projects/{project_id}/procurement/orders/{order_id}", response_model=OrderOut)
def update_order(project_id: uuid.UUID, order_id: uuid.UUID, payload: OrderUpdate, access: TenantAccess = Depends(project_data_access("procurement.manage"))) -> OrderOut:
    return service.update_order(access.session, access.principal, project_id, order_id, payload)


@router.post("/projects/{project_id}/procurement/orders/{order_id}/submit", response_model=OrderOut)
def submit_order(project_id: uuid.UUID, order_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("procurement.submit"))) -> OrderOut:
    return service.submit_order(access.session, access.principal, project_id, order_id)


@router.post("/projects/{project_id}/procurement/orders/{order_id}/review", response_model=OrderOut)
def review_order(project_id: uuid.UUID, order_id: uuid.UUID, payload: ReviewRequest, access: TenantAccess = Depends(project_data_access("procurement.review"))) -> OrderOut:
    return service.review_order(access.session, access.principal, project_id, order_id, payload)


@router.post("/projects/{project_id}/procurement/orders/{order_id}/cancel", response_model=OrderOut)
def cancel_order(project_id: uuid.UUID, order_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("procurement.manage"))) -> OrderOut:
    return service.cancel_order(access.session, access.principal, project_id, order_id)


@router.post("/projects/{project_id}/procurement/orders/{order_id}/close", response_model=OrderOut)
def close_order(project_id: uuid.UUID, order_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("procurement.manage"))) -> OrderOut:
    return service.close_order(access.session, access.principal, project_id, order_id)


@router.get("/projects/{project_id}/procurement/orders/{order_id}/changes", response_model=Page[OrderChangeOut])
def list_order_changes(project_id: uuid.UUID, order_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("procurement.read")), params: PageParams = Depends(pagination_params)) -> Page[OrderChangeOut]:
    items, total = service.list_order_changes(access.session, access.principal.tenant_id, project_id, order_id, params)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/procurement/orders/{order_id}/changes", response_model=OrderChangeOut, status_code=status.HTTP_201_CREATED)
def create_order_change(project_id: uuid.UUID, order_id: uuid.UUID, payload: OrderChangeCreate, access: TenantAccess = Depends(project_data_access("procurement.manage"))) -> OrderChangeOut:
    return service.create_order_change(access.session, access.principal, project_id, order_id, payload)


@router.post("/projects/{project_id}/procurement/orders/{order_id}/changes/{change_id}/submit", response_model=OrderChangeOut)
def submit_order_change(project_id: uuid.UUID, order_id: uuid.UUID, change_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("procurement.submit"))) -> OrderChangeOut:
    return service.submit_order_change(access.session, access.principal, project_id, order_id, change_id)


@router.post("/projects/{project_id}/procurement/orders/{order_id}/changes/{change_id}/review", response_model=OrderChangeOut)
def review_order_change(project_id: uuid.UUID, order_id: uuid.UUID, change_id: uuid.UUID, payload: ReviewRequest, access: TenantAccess = Depends(project_data_access("procurement.review"))) -> OrderChangeOut:
    return service.review_order_change(access.session, access.principal, project_id, order_id, change_id, payload)


@router.get("/projects/{project_id}/procurement/receipts", response_model=Page[ReceiptOut])
def list_receipts(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_data_access("procurement.read")),
    params: PageParams = Depends(pagination_params),
    order_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
) -> Page[ReceiptOut]:
    items, total = service.list_receipts(access.session, access.principal.tenant_id, project_id, params, order_id=order_id, status_filter=status_filter)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/procurement/receipts", response_model=ReceiptOut, status_code=status.HTTP_201_CREATED)
def create_receipt(
    project_id: uuid.UUID,
    payload: ReceiptCreate,
    access: TenantAccess = Depends(project_data_access("procurement.receive")),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
) -> ReceiptOut:
    return service.create_receipt(access.session, access.principal, project_id, payload, idempotency_key=idempotency_key)


@router.get("/projects/{project_id}/procurement/receipts/{receipt_id}", response_model=ReceiptOut)
def get_receipt(project_id: uuid.UUID, receipt_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("procurement.read"))) -> ReceiptOut:
    return service.get_receipt(access.session, access.principal.tenant_id, project_id, receipt_id)


@router.post("/projects/{project_id}/procurement/receipts/{receipt_id}/reverse", response_model=ReceiptOut)
def reverse_receipt(project_id: uuid.UUID, receipt_id: uuid.UUID, payload: ReviewRequest, access: TenantAccess = Depends(project_data_access("procurement.review"))) -> ReceiptOut:
    return service.reverse_receipt(access.session, access.principal, project_id, receipt_id, payload.comment or "reversal")


@router.get("/projects/{project_id}/procurement/returns", response_model=Page[ReturnOut])
def list_returns(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("procurement.read")), params: PageParams = Depends(pagination_params)) -> Page[ReturnOut]:
    items, total = service.list_returns(access.session, access.principal.tenant_id, project_id, params)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/procurement/returns", response_model=ReturnOut, status_code=status.HTTP_201_CREATED)
def create_return(project_id: uuid.UUID, payload: ReturnCreate, access: TenantAccess = Depends(project_data_access("procurement.review"))) -> ReturnOut:
    return service.create_return(access.session, access.principal, project_id, payload)
