"""Contract, change and payment HTTP endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, status

from app.core.pagination import Page, PageParams, build_page, pagination_params
from app.core.tenant_dependencies import (
    TenantAccess,
    project_access,
    project_access_by_row,
)
from app.modules.contracts import service
from app.modules.contracts.access import (
    change_project_id,
    contract_project_id,
    finance_access,
    finance_read_row,
    plan_project_id,
    receipt_project_id,
)
from app.modules.contracts.schemas import (
    ContractChangeCreate,
    ContractChangeOut,
    ContractCreate,
    ContractOut,
    ContractPaymentSummary,
    ContractReview,
    ContractUpdate,
    ContractVersionOut,
    PaymentPlanCreate,
    PaymentPlanOut,
    PaymentPlanUpdate,
    PaymentReceiptCreate,
    PaymentReceiptOut,
    ReceiptReversalRequest,
)

router = APIRouter(tags=["contracts"])

contract_read_row = finance_read_row(
    path_param="contract_id",
    resource_type="contract",
    label="Contract",
    permission="contract.read",
    resolve=contract_project_id,
)
contract_manage_row = finance_read_row(
    path_param="contract_id",
    resource_type="contract",
    label="Contract",
    permission="contract.manage",
    resolve=contract_project_id,
)
contract_review_row = finance_read_row(
    path_param="contract_id",
    resource_type="contract",
    label="Contract",
    permission="contract.review",
    resolve=contract_project_id,
)
change_manage_row = finance_read_row(
    path_param="change_id",
    resource_type="contract_change",
    label="Contract change",
    permission="contract.manage",
    resolve=change_project_id,
)
change_review_row = finance_read_row(
    path_param="change_id",
    resource_type="contract_change",
    label="Contract change",
    permission="contract.review",
    resolve=change_project_id,
)
plan_read_row = finance_read_row(
    path_param="contract_id",
    resource_type="payment_plan",
    label="Payment plan",
    permission="payment.read",
    resolve=contract_project_id,
)
plan_manage_row = finance_read_row(
    path_param="plan_id",
    resource_type="payment_plan",
    label="Payment plan",
    permission="payment.manage",
    resolve=plan_project_id,
)
receipt_read_row = finance_read_row(
    path_param="contract_id",
    resource_type="payment_receipt",
    label="Payment receipt",
    permission="payment.read",
    resolve=contract_project_id,
)
receipt_manage_row = finance_read_row(
    path_param="receipt_id",
    resource_type="payment_receipt",
    label="Payment receipt",
    permission="payment.manage",
    resolve=receipt_project_id,
)
plan_manage_on_contract_row = finance_read_row(
    path_param="contract_id",
    resource_type="payment_plan",
    label="Payment plan",
    permission="payment.manage",
    resolve=contract_project_id,
)
receipt_manage_on_contract_row = finance_read_row(
    path_param="contract_id",
    resource_type="payment_receipt",
    label="Payment receipt",
    permission="payment.manage",
    resolve=contract_project_id,
)
receipt_manage_row = project_access_by_row(
    path_param="receipt_id",
    resource_type="payment_receipt",
    label="Payment receipt",
    permission="payment.manage",
    resolve=receipt_project_id,
)


@router.get("/contracts", response_model=Page[ContractOut])
def list_contracts(
    access: TenantAccess = Depends(finance_access("contract.read")),
    params: PageParams = Depends(pagination_params),
    project_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    keyword: str | None = Query(default=None, max_length=200),
) -> Page[ContractOut]:
    items, total = service.list_contracts(
        access.session,
        access.principal,
        params,
        project_id=project_id,
        status_filter=status_filter,
        keyword=keyword,
    )
    return build_page(items, total, params)


@router.get("/contracts/{contract_id}", response_model=ContractOut)
def get_contract(
    contract_id: uuid.UUID,
    access: TenantAccess = Depends(contract_read_row),
) -> ContractOut:
    return service.get_contract(access.session, access.principal, contract_id)


@router.patch("/contracts/{contract_id}", response_model=ContractOut)
def update_contract(
    contract_id: uuid.UUID,
    payload: ContractUpdate,
    access: TenantAccess = Depends(contract_manage_row),
) -> ContractOut:
    return service.update_contract(access.session, access.principal, contract_id, payload)


@router.post("/contracts/{contract_id}/submit", response_model=ContractOut)
def submit_contract(
    contract_id: uuid.UUID,
    access: TenantAccess = Depends(contract_manage_row),
) -> ContractOut:
    return service.submit_contract(access.session, access.principal, contract_id)


@router.post("/contracts/{contract_id}/review", response_model=ContractOut)
def review_contract(
    contract_id: uuid.UUID,
    payload: ContractReview,
    access: TenantAccess = Depends(contract_review_row),
) -> ContractOut:
    return service.review_contract(access.session, access.principal, contract_id, payload)


@router.get("/contracts/{contract_id}/versions", response_model=list[ContractVersionOut])
def list_contract_versions(
    contract_id: uuid.UUID,
    access: TenantAccess = Depends(contract_read_row),
) -> list[ContractVersionOut]:
    return service.list_contract_versions(access.session, access.principal, contract_id)


@router.get("/contracts/{contract_id}/changes", response_model=list[ContractChangeOut])
def list_contract_changes(
    contract_id: uuid.UUID,
    access: TenantAccess = Depends(contract_read_row),
) -> list[ContractChangeOut]:
    return service.list_contract_changes(access.session, access.principal, contract_id)


@router.post(
    "/contracts/{contract_id}/changes",
    response_model=ContractChangeOut,
    status_code=status.HTTP_201_CREATED,
)
def create_contract_change(
    contract_id: uuid.UUID,
    payload: ContractChangeCreate,
    access: TenantAccess = Depends(contract_manage_row),
) -> ContractChangeOut:
    return service.create_contract_change(access.session, access.principal, contract_id, payload)


@router.get("/contract-changes", response_model=Page[ContractChangeOut])
def list_global_changes(
    access: TenantAccess = Depends(finance_access("contract.read")),
    params: PageParams = Depends(pagination_params),
    status_filter: str | None = Query(default=None, alias="status"),
) -> Page[ContractChangeOut]:
    items, total = service.list_global_changes(
        access.session, access.principal, params, status_filter=status_filter
    )
    return build_page(items, total, params)


@router.patch("/contract-changes/{change_id}", response_model=ContractChangeOut)
def update_contract_change(
    change_id: uuid.UUID,
    payload: ContractChangeCreate,
    access: TenantAccess = Depends(change_manage_row),
) -> ContractChangeOut:
    return service.update_contract_change(access.session, access.principal, change_id, payload)


@router.post("/contract-changes/{change_id}/submit", response_model=ContractChangeOut)
def submit_contract_change(
    change_id: uuid.UUID,
    access: TenantAccess = Depends(change_manage_row),
) -> ContractChangeOut:
    return service.submit_contract_change(access.session, access.principal, change_id)


@router.post("/contract-changes/{change_id}/review", response_model=ContractChangeOut)
def review_contract_change(
    change_id: uuid.UUID,
    payload: ContractReview,
    access: TenantAccess = Depends(change_review_row),
) -> ContractChangeOut:
    return service.review_contract_change(access.session, access.principal, change_id, payload)


@router.get("/contracts/{contract_id}/payment-plans", response_model=list[PaymentPlanOut])
def list_payment_plans(
    contract_id: uuid.UUID,
    access: TenantAccess = Depends(plan_read_row),
) -> list[PaymentPlanOut]:
    return service.list_payment_plans(access.session, access.principal, contract_id)


@router.post(
    "/contracts/{contract_id}/payment-plans",
    response_model=PaymentPlanOut,
    status_code=status.HTTP_201_CREATED,
)
def create_payment_plan(
    contract_id: uuid.UUID,
    payload: PaymentPlanCreate,
    access: TenantAccess = Depends(plan_manage_on_contract_row),
) -> PaymentPlanOut:
    return service.create_payment_plan(access.session, access.principal, contract_id, payload)


@router.patch("/payment-plans/{plan_id}", response_model=PaymentPlanOut)
def update_payment_plan(
    plan_id: uuid.UUID,
    payload: PaymentPlanUpdate,
    access: TenantAccess = Depends(plan_manage_row),
) -> PaymentPlanOut:
    return service.update_payment_plan(access.session, access.principal, plan_id, payload)


@router.get("/contracts/{contract_id}/receipts", response_model=list[PaymentReceiptOut])
def list_receipts(
    contract_id: uuid.UUID,
    access: TenantAccess = Depends(receipt_read_row),
) -> list[PaymentReceiptOut]:
    return service.list_receipts(access.session, access.principal, contract_id)


@router.post(
    "/contracts/{contract_id}/receipts",
    response_model=PaymentReceiptOut,
    status_code=status.HTTP_201_CREATED,
)
def register_receipt(
    contract_id: uuid.UUID,
    payload: PaymentReceiptCreate,
    access: TenantAccess = Depends(receipt_manage_on_contract_row),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> PaymentReceiptOut:
    return service.register_receipt(
        access.session,
        access.principal,
        contract_id,
        payload,
        idempotency_key=idempotency_key,
    )


@router.post("/payment-receipts/{receipt_id}/reverse", response_model=PaymentReceiptOut)
def reverse_receipt(
    receipt_id: uuid.UUID,
    payload: ReceiptReversalRequest,
    access: TenantAccess = Depends(receipt_manage_row),
) -> PaymentReceiptOut:
    return service.reverse_receipt(access.session, access.principal, receipt_id, payload.reason)


@router.get("/contracts/{contract_id}/payment-summary", response_model=ContractPaymentSummary)
def payment_summary(
    contract_id: uuid.UUID,
    access: TenantAccess = Depends(plan_read_row),
) -> ContractPaymentSummary:
    return service.payment_summary(access.session, access.principal, contract_id)


@router.get("/projects/{project_id}/contracts", response_model=Page[ContractOut])
def list_project_contracts(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("contract.read")),
    params: PageParams = Depends(pagination_params),
    status_filter: str | None = Query(default=None, alias="status"),
) -> Page[ContractOut]:
    items, total = service.list_project_contracts(
        access.session,
        access.principal.tenant_id,
        project_id,
        params,
        status_filter=status_filter,
    )
    return build_page(items, total, params)


@router.post(
    "/projects/{project_id}/contracts",
    response_model=ContractOut,
    status_code=status.HTTP_201_CREATED,
)
def create_contract(
    project_id: uuid.UUID,
    payload: ContractCreate,
    access: TenantAccess = Depends(project_access("contract.manage")),
) -> ContractOut:
    return service.create_contract(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
