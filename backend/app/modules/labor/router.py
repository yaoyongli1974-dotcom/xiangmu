from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.core.pagination import Page, PageParams, build_page, pagination_params
from app.core.tenant_dependencies import TenantAccess
from app.modules.labor import service
from app.modules.labor.schemas import (
    ContractChangeCreate,
    ContractChangeOut,
    ContractCreate,
    ContractOut,
    ContractUpdate,
    MeasurementCreate,
    MeasurementOut,
    ReviewRequest,
    SettlementCreate,
    SettlementOut,
    TeamCreate,
    TeamOut,
    TeamUpdate,
    WorkRecordCreate,
    WorkRecordOut,
)
from app.modules.v010_scope import operation_access, project_data_access

router = APIRouter(tags=["labor"])


@router.get("/labor-teams", response_model=Page[TeamOut])
def list_teams(access: TenantAccess = Depends(operation_access("labor.read")), params: PageParams = Depends(pagination_params)) -> Page[TeamOut]:
    items, total = service.list_teams(access.session, access.principal.tenant_id, params)
    return build_page(items, total, params)


@router.post("/labor-teams", response_model=TeamOut, status_code=status.HTTP_201_CREATED)
def create_team(payload: TeamCreate, access: TenantAccess = Depends(operation_access("labor.manage"))) -> TeamOut:
    return service.create_team(access.session, access.principal, payload)


@router.patch("/labor-teams/{team_id}", response_model=TeamOut)
def update_team(team_id: uuid.UUID, payload: TeamUpdate, access: TenantAccess = Depends(operation_access("labor.manage"))) -> TeamOut:
    return service.update_team(access.session, access.principal, team_id, payload)


@router.get("/projects/{project_id}/labor/contracts", response_model=Page[ContractOut])
def list_contracts(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("labor.read")), params: PageParams = Depends(pagination_params), status_filter: str | None = Query(default=None, alias="status"), partner_id: uuid.UUID | None = Query(default=None), keyword: str | None = Query(default=None, max_length=200)) -> Page[ContractOut]:
    items, total = service.list_contracts(access.session, access.principal.tenant_id, project_id, params, status_filter=status_filter, partner_id=partner_id, keyword=keyword)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/labor/contracts", response_model=ContractOut, status_code=status.HTTP_201_CREATED)
def create_contract(project_id: uuid.UUID, payload: ContractCreate, access: TenantAccess = Depends(project_data_access("labor.manage"))) -> ContractOut:
    return service.create_contract(access.session, access.principal, project_id, payload)


@router.get("/projects/{project_id}/labor/contracts/{contract_id}", response_model=ContractOut)
def get_contract(project_id: uuid.UUID, contract_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("labor.read"))) -> ContractOut:
    return service.get_contract(access.session, access.principal.tenant_id, project_id, contract_id)


@router.patch("/projects/{project_id}/labor/contracts/{contract_id}", response_model=ContractOut)
def update_contract(project_id: uuid.UUID, contract_id: uuid.UUID, payload: ContractUpdate, access: TenantAccess = Depends(project_data_access("labor.manage"))) -> ContractOut:
    return service.update_contract(access.session, access.principal, project_id, contract_id, payload)


@router.post("/projects/{project_id}/labor/contracts/{contract_id}/submit", response_model=ContractOut)
def submit_contract(project_id: uuid.UUID, contract_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("labor.submit"))) -> ContractOut:
    return service.submit_contract(access.session, access.principal, project_id, contract_id)


@router.post("/projects/{project_id}/labor/contracts/{contract_id}/review", response_model=ContractOut)
def review_contract(project_id: uuid.UUID, contract_id: uuid.UUID, payload: ReviewRequest, access: TenantAccess = Depends(project_data_access("labor.review"))) -> ContractOut:
    return service.review_contract(access.session, access.principal, project_id, contract_id, payload)


@router.post("/projects/{project_id}/labor/contracts/{contract_id}/terminate", response_model=ContractOut)
def terminate_contract(project_id: uuid.UUID, contract_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("labor.manage"))) -> ContractOut:
    return service.terminate_contract(access.session, access.principal, project_id, contract_id)


@router.get("/projects/{project_id}/labor/contracts/{contract_id}/changes", response_model=Page[ContractChangeOut])
def list_contract_changes(project_id: uuid.UUID, contract_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("labor.read")), params: PageParams = Depends(pagination_params)) -> Page[ContractChangeOut]:
    items, total = service.list_contract_changes(access.session, access.principal.tenant_id, project_id, contract_id, params)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/labor/contracts/{contract_id}/changes", response_model=ContractChangeOut, status_code=status.HTTP_201_CREATED)
def create_contract_change(project_id: uuid.UUID, contract_id: uuid.UUID, payload: ContractChangeCreate, access: TenantAccess = Depends(project_data_access("labor.manage"))) -> ContractChangeOut:
    return service.create_contract_change(access.session, access.principal, project_id, contract_id, payload)


@router.post("/projects/{project_id}/labor/contracts/{contract_id}/changes/{change_id}/submit", response_model=ContractChangeOut)
def submit_contract_change(project_id: uuid.UUID, contract_id: uuid.UUID, change_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("labor.submit"))) -> ContractChangeOut:
    return service.submit_contract_change(access.session, access.principal, project_id, contract_id, change_id)


@router.post("/projects/{project_id}/labor/contracts/{contract_id}/changes/{change_id}/review", response_model=ContractChangeOut)
def review_contract_change(project_id: uuid.UUID, contract_id: uuid.UUID, change_id: uuid.UUID, payload: ReviewRequest, access: TenantAccess = Depends(project_data_access("labor.review"))) -> ContractChangeOut:
    return service.review_contract_change(access.session, access.principal, project_id, contract_id, change_id, payload)


@router.get("/projects/{project_id}/labor/work-records", response_model=Page[WorkRecordOut])
def list_work_records(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("labor.read")), params: PageParams = Depends(pagination_params), labor_contract_id: uuid.UUID | None = Query(default=None), status_filter: str | None = Query(default=None, alias="status")) -> Page[WorkRecordOut]:
    items, total = service.list_work_records(access.session, access.principal.tenant_id, project_id, params, labor_contract_id=labor_contract_id, status_filter=status_filter)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/labor/work-records", response_model=WorkRecordOut, status_code=status.HTTP_201_CREATED)
def create_work_record(project_id: uuid.UUID, payload: WorkRecordCreate, access: TenantAccess = Depends(project_data_access("labor.manage"))) -> WorkRecordOut:
    return service.create_work_record(access.session, access.principal, project_id, payload)


@router.get("/projects/{project_id}/labor/work-records/{record_id}", response_model=WorkRecordOut)
def get_work_record(project_id: uuid.UUID, record_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("labor.read"))) -> WorkRecordOut:
    return service.get_work_record(access.session, access.principal.tenant_id, project_id, record_id)


@router.post("/projects/{project_id}/labor/work-records/{record_id}/submit", response_model=WorkRecordOut)
def submit_work_record(project_id: uuid.UUID, record_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("labor.submit"))) -> WorkRecordOut:
    return service.submit_work_record(access.session, access.principal, project_id, record_id)


@router.post("/projects/{project_id}/labor/work-records/{record_id}/review", response_model=WorkRecordOut)
def review_work_record(project_id: uuid.UUID, record_id: uuid.UUID, payload: ReviewRequest, access: TenantAccess = Depends(project_data_access("labor.review"))) -> WorkRecordOut:
    return service.review_work_record(access.session, access.principal, project_id, record_id, payload)


@router.post("/projects/{project_id}/labor/work-records/{record_id}/cancel", response_model=WorkRecordOut)
def cancel_work_record(project_id: uuid.UUID, record_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("labor.manage"))) -> WorkRecordOut:
    return service.cancel_work_record(access.session, access.principal, project_id, record_id)


@router.get("/projects/{project_id}/labor/measurements", response_model=Page[MeasurementOut])
def list_measurements(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("labor.read")), params: PageParams = Depends(pagination_params), labor_contract_id: uuid.UUID | None = Query(default=None), status_filter: str | None = Query(default=None, alias="status")) -> Page[MeasurementOut]:
    items, total = service.list_measurements(access.session, access.principal.tenant_id, project_id, params, labor_contract_id=labor_contract_id, status_filter=status_filter)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/labor/measurements", response_model=MeasurementOut, status_code=status.HTTP_201_CREATED)
def create_measurement(project_id: uuid.UUID, payload: MeasurementCreate, access: TenantAccess = Depends(project_data_access("labor.manage"))) -> MeasurementOut:
    return service.create_measurement(access.session, access.principal, project_id, payload)


@router.get("/projects/{project_id}/labor/measurements/{measurement_id}", response_model=MeasurementOut)
def get_measurement(project_id: uuid.UUID, measurement_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("labor.read"))) -> MeasurementOut:
    return service.get_measurement(access.session, access.principal.tenant_id, project_id, measurement_id)


@router.post("/projects/{project_id}/labor/measurements/{measurement_id}/submit", response_model=MeasurementOut)
def submit_measurement(project_id: uuid.UUID, measurement_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("labor.submit"))) -> MeasurementOut:
    return service.submit_measurement(access.session, access.principal, project_id, measurement_id)


@router.post("/projects/{project_id}/labor/measurements/{measurement_id}/review", response_model=MeasurementOut)
def review_measurement(project_id: uuid.UUID, measurement_id: uuid.UUID, payload: ReviewRequest, access: TenantAccess = Depends(project_data_access("labor.review"))) -> MeasurementOut:
    return service.review_measurement(access.session, access.principal, project_id, measurement_id, payload)


@router.get("/projects/{project_id}/labor/settlements", response_model=Page[SettlementOut])
def list_settlements(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("labor.read")), params: PageParams = Depends(pagination_params), labor_contract_id: uuid.UUID | None = Query(default=None), status_filter: str | None = Query(default=None, alias="status")) -> Page[SettlementOut]:
    items, total = service.list_settlements(access.session, access.principal.tenant_id, project_id, params, labor_contract_id=labor_contract_id, status_filter=status_filter)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/labor/settlements", response_model=SettlementOut, status_code=status.HTTP_201_CREATED)
def create_settlement(project_id: uuid.UUID, payload: SettlementCreate, access: TenantAccess = Depends(project_data_access("labor.settle"))) -> SettlementOut:
    return service.create_settlement(access.session, access.principal, project_id, payload)


@router.get("/projects/{project_id}/labor/settlements/{settlement_id}", response_model=SettlementOut)
def get_settlement(project_id: uuid.UUID, settlement_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("labor.read"))) -> SettlementOut:
    return service.get_settlement(access.session, access.principal.tenant_id, project_id, settlement_id)


@router.post("/projects/{project_id}/labor/settlements/{settlement_id}/submit", response_model=SettlementOut)
def submit_settlement(project_id: uuid.UUID, settlement_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("labor.settle"))) -> SettlementOut:
    return service.submit_settlement(access.session, access.principal, project_id, settlement_id)


@router.post("/projects/{project_id}/labor/settlements/{settlement_id}/review", response_model=SettlementOut)
def confirm_settlement(project_id: uuid.UUID, settlement_id: uuid.UUID, payload: ReviewRequest, access: TenantAccess = Depends(project_data_access("labor.review"))) -> SettlementOut:
    return service.confirm_settlement(access.session, access.principal, project_id, settlement_id, payload)
