from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.core.pagination import Page, PageParams, build_page, pagination_params
from app.core.tenant_dependencies import TenantAccess
from app.modules.subcontract import service
from app.modules.subcontract.schemas import (
    ChangeCreate,
    ChangeOut,
    MeasurementCreate,
    MeasurementOut,
    ReviewRequest,
    SettlementCreate,
    SettlementOut,
    SubCreate,
    SubOut,
    SubUpdate,
)
from app.modules.v010_scope import project_data_access

router = APIRouter(tags=["subcontract"])


@router.get("/projects/{project_id}/subcontracts", response_model=Page[SubOut])
def list_subcontracts(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_data_access("subcontract.read")),
    params: PageParams = Depends(pagination_params),
    status_filter: str | None = Query(default=None, alias="status"),
    partner_id: uuid.UUID | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=200),
) -> Page[SubOut]:
    items, total = service.list_subcontracts(access.session, access.principal.tenant_id, project_id, params, status_filter=status_filter, partner_id=partner_id, keyword=keyword)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/subcontracts", response_model=SubOut, status_code=status.HTTP_201_CREATED)
def create_subcontract(project_id: uuid.UUID, payload: SubCreate, access: TenantAccess = Depends(project_data_access("subcontract.manage"))) -> SubOut:
    return service.create_subcontract(access.session, access.principal, project_id, payload)


@router.get("/projects/{project_id}/subcontracts/{sub_id}", response_model=SubOut)
def get_subcontract(project_id: uuid.UUID, sub_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("subcontract.read"))) -> SubOut:
    return service.get_subcontract(access.session, access.principal.tenant_id, project_id, sub_id)


@router.patch("/projects/{project_id}/subcontracts/{sub_id}", response_model=SubOut)
def update_subcontract(project_id: uuid.UUID, sub_id: uuid.UUID, payload: SubUpdate, access: TenantAccess = Depends(project_data_access("subcontract.manage"))) -> SubOut:
    return service.update_subcontract(access.session, access.principal, project_id, sub_id, payload)


@router.post("/projects/{project_id}/subcontracts/{sub_id}/submit", response_model=SubOut)
def submit_subcontract(project_id: uuid.UUID, sub_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("subcontract.submit"))) -> SubOut:
    return service.submit_subcontract(access.session, access.principal, project_id, sub_id)


@router.post("/projects/{project_id}/subcontracts/{sub_id}/review", response_model=SubOut)
def review_subcontract(project_id: uuid.UUID, sub_id: uuid.UUID, payload: ReviewRequest, access: TenantAccess = Depends(project_data_access("subcontract.review"))) -> SubOut:
    return service.review_subcontract(access.session, access.principal, project_id, sub_id, payload)


@router.post("/projects/{project_id}/subcontracts/{sub_id}/terminate", response_model=SubOut)
def terminate_subcontract(project_id: uuid.UUID, sub_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("subcontract.manage"))) -> SubOut:
    return service.terminate_subcontract(access.session, access.principal, project_id, sub_id)


@router.get("/projects/{project_id}/subcontracts/{sub_id}/changes", response_model=Page[ChangeOut])
def list_changes(project_id: uuid.UUID, sub_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("subcontract.read")), params: PageParams = Depends(pagination_params)) -> Page[ChangeOut]:
    items, total = service.list_changes(access.session, access.principal.tenant_id, project_id, sub_id, params)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/subcontracts/{sub_id}/changes", response_model=ChangeOut, status_code=status.HTTP_201_CREATED)
def create_change(project_id: uuid.UUID, sub_id: uuid.UUID, payload: ChangeCreate, access: TenantAccess = Depends(project_data_access("subcontract.manage"))) -> ChangeOut:
    return service.create_change(access.session, access.principal, project_id, sub_id, payload)


@router.post("/projects/{project_id}/subcontracts/{sub_id}/changes/{change_id}/submit", response_model=ChangeOut)
def submit_change(project_id: uuid.UUID, sub_id: uuid.UUID, change_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("subcontract.submit"))) -> ChangeOut:
    return service.submit_change(access.session, access.principal, project_id, sub_id, change_id)


@router.post("/projects/{project_id}/subcontracts/{sub_id}/changes/{change_id}/review", response_model=ChangeOut)
def review_change(project_id: uuid.UUID, sub_id: uuid.UUID, change_id: uuid.UUID, payload: ReviewRequest, access: TenantAccess = Depends(project_data_access("subcontract.review"))) -> ChangeOut:
    return service.review_change(access.session, access.principal, project_id, sub_id, change_id, payload)


@router.get("/projects/{project_id}/subcontracts/measurements", response_model=Page[MeasurementOut])
def list_measurements(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_data_access("subcontract.read")),
    params: PageParams = Depends(pagination_params),
    subcontract_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
) -> Page[MeasurementOut]:
    items, total = service.list_measurements(access.session, access.principal.tenant_id, project_id, params, subcontract_id=subcontract_id, status_filter=status_filter)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/subcontracts/measurements", response_model=MeasurementOut, status_code=status.HTTP_201_CREATED)
def create_measurement(project_id: uuid.UUID, payload: MeasurementCreate, access: TenantAccess = Depends(project_data_access("subcontract.measure"))) -> MeasurementOut:
    return service.create_measurement(access.session, access.principal, project_id, payload)


@router.get("/projects/{project_id}/subcontracts/measurements/{measurement_id}", response_model=MeasurementOut)
def get_measurement(project_id: uuid.UUID, measurement_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("subcontract.read"))) -> MeasurementOut:
    return service.get_measurement(access.session, access.principal.tenant_id, project_id, measurement_id)


@router.post("/projects/{project_id}/subcontracts/measurements/{measurement_id}/submit", response_model=MeasurementOut)
def submit_measurement(project_id: uuid.UUID, measurement_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("subcontract.measure"))) -> MeasurementOut:
    return service.submit_measurement(access.session, access.principal, project_id, measurement_id)


@router.post("/projects/{project_id}/subcontracts/measurements/{measurement_id}/review", response_model=MeasurementOut)
def review_measurement(project_id: uuid.UUID, measurement_id: uuid.UUID, payload: ReviewRequest, access: TenantAccess = Depends(project_data_access("subcontract.review"))) -> MeasurementOut:
    return service.review_measurement(access.session, access.principal, project_id, measurement_id, payload)


@router.post("/projects/{project_id}/subcontracts/measurements/{measurement_id}/cancel", response_model=MeasurementOut)
def cancel_measurement(project_id: uuid.UUID, measurement_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("subcontract.manage"))) -> MeasurementOut:
    return service.cancel_measurement(access.session, access.principal, project_id, measurement_id)


@router.get("/projects/{project_id}/subcontracts/settlements", response_model=Page[SettlementOut])
def list_settlements(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_data_access("subcontract.read")),
    params: PageParams = Depends(pagination_params),
    subcontract_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
) -> Page[SettlementOut]:
    items, total = service.list_settlements(access.session, access.principal.tenant_id, project_id, params, subcontract_id=subcontract_id, status_filter=status_filter)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/subcontracts/settlements", response_model=SettlementOut, status_code=status.HTTP_201_CREATED)
def create_settlement(project_id: uuid.UUID, payload: SettlementCreate, access: TenantAccess = Depends(project_data_access("subcontract.settle"))) -> SettlementOut:
    return service.create_settlement(access.session, access.principal, project_id, payload)


@router.get("/projects/{project_id}/subcontracts/settlements/{settlement_id}", response_model=SettlementOut)
def get_settlement(project_id: uuid.UUID, settlement_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("subcontract.read"))) -> SettlementOut:
    return service.get_settlement(access.session, access.principal.tenant_id, project_id, settlement_id)


@router.post("/projects/{project_id}/subcontracts/settlements/{settlement_id}/submit", response_model=SettlementOut)
def submit_settlement(project_id: uuid.UUID, settlement_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("subcontract.settle"))) -> SettlementOut:
    return service.submit_settlement(access.session, access.principal, project_id, settlement_id)


@router.post("/projects/{project_id}/subcontracts/settlements/{settlement_id}/review", response_model=SettlementOut)
def confirm_settlement(project_id: uuid.UUID, settlement_id: uuid.UUID, payload: ReviewRequest, access: TenantAccess = Depends(project_data_access("subcontract.review"))) -> SettlementOut:
    return service.confirm_settlement(access.session, access.principal, project_id, settlement_id, payload)
