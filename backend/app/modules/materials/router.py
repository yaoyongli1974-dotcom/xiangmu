from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, status

from app.core.pagination import Page, PageParams, build_page, pagination_params
from app.core.tenant_dependencies import TenantAccess
from app.modules.materials import service
from app.modules.materials.schemas import (
    AdjustmentCreate,
    AdjustmentOut,
    CategoryIn,
    CategoryOut,
    IssueCreate,
    IssueOut,
    MaterialCreate,
    MaterialOut,
    MaterialUpdate,
    ReturnCreate,
    ReturnOut,
    StockBalanceOut,
    StockTxnOut,
    UnitIn,
    UnitOut,
    WarehouseCreate,
    WarehouseOut,
)
from app.modules.v010_scope import operation_access, project_data_access

router = APIRouter(tags=["materials"])


@router.get("/material-categories", response_model=Page[CategoryOut])
def list_categories(access: TenantAccess = Depends(operation_access("materials.read")), params: PageParams = Depends(pagination_params)) -> Page[CategoryOut]:
    items, total = service.list_categories(access.session, access.principal.tenant_id, params)
    return build_page(items, total, params)


@router.post("/material-categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(payload: CategoryIn, access: TenantAccess = Depends(operation_access("materials.manage"))) -> CategoryOut:
    return service.create_category(access.session, access.principal, payload)


@router.get("/material-units", response_model=Page[UnitOut])
def list_units(access: TenantAccess = Depends(operation_access("materials.read")), params: PageParams = Depends(pagination_params)) -> Page[UnitOut]:
    items, total = service.list_units(access.session, access.principal.tenant_id, params)
    return build_page(items, total, params)


@router.post("/material-units", response_model=UnitOut, status_code=status.HTTP_201_CREATED)
def create_unit(payload: UnitIn, access: TenantAccess = Depends(operation_access("materials.manage"))) -> UnitOut:
    return service.create_unit(access.session, access.principal, payload)


@router.get("/materials", response_model=Page[MaterialOut])
def list_materials(
    access: TenantAccess = Depends(operation_access("materials.read")),
    params: PageParams = Depends(pagination_params),
    keyword: str | None = Query(default=None, max_length=200),
    category_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
) -> Page[MaterialOut]:
    items, total = service.list_materials(access.session, access.principal.tenant_id, params, keyword=keyword, category_id=category_id, status_filter=status_filter)
    return build_page(items, total, params)


@router.post("/materials", response_model=MaterialOut, status_code=status.HTTP_201_CREATED)
def create_material(payload: MaterialCreate, access: TenantAccess = Depends(operation_access("materials.manage"))) -> MaterialOut:
    return service.create_material(access.session, access.principal, payload)


@router.get("/materials/{material_id}", response_model=MaterialOut)
def get_material(material_id: uuid.UUID, access: TenantAccess = Depends(operation_access("materials.read"))) -> MaterialOut:
    return service.get_material(access.session, access.principal.tenant_id, material_id)


@router.patch("/materials/{material_id}", response_model=MaterialOut)
def update_material(material_id: uuid.UUID, payload: MaterialUpdate, access: TenantAccess = Depends(operation_access("materials.manage"))) -> MaterialOut:
    return service.update_material(access.session, access.principal, material_id, payload)


@router.get("/projects/{project_id}/materials/warehouses", response_model=Page[WarehouseOut])
def list_warehouses(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("materials.read")), params: PageParams = Depends(pagination_params)) -> Page[WarehouseOut]:
    items, total = service.list_warehouses(access.session, access.principal.tenant_id, project_id, params)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/materials/warehouses", response_model=WarehouseOut, status_code=status.HTTP_201_CREATED)
def create_warehouse(project_id: uuid.UUID, payload: WarehouseCreate, access: TenantAccess = Depends(project_data_access("materials.manage"))) -> WarehouseOut:
    return service.create_warehouse(access.session, access.principal, project_id, payload)


@router.get("/projects/{project_id}/materials/stock", response_model=Page[StockBalanceOut])
def list_stock(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_data_access("materials.read")),
    params: PageParams = Depends(pagination_params),
    warehouse_id: uuid.UUID | None = Query(default=None),
    material_id: uuid.UUID | None = Query(default=None),
) -> Page[StockBalanceOut]:
    items, total = service.list_stock(access.session, access.principal.tenant_id, project_id, params, warehouse_id=warehouse_id, material_id=material_id)
    return build_page(items, total, params)


@router.get("/projects/{project_id}/materials/stock/transactions", response_model=Page[StockTxnOut])
def list_transactions(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_data_access("materials.read")),
    params: PageParams = Depends(pagination_params),
    warehouse_id: uuid.UUID | None = Query(default=None),
    material_id: uuid.UUID | None = Query(default=None),
    txn_type: str | None = Query(default=None),
) -> Page[StockTxnOut]:
    items, total = service.list_transactions(access.session, access.principal.tenant_id, project_id, params, warehouse_id=warehouse_id, material_id=material_id, txn_type=txn_type)
    return build_page(items, total, params)


@router.get("/projects/{project_id}/materials/issues", response_model=Page[IssueOut])
def list_issues(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("materials.read")), params: PageParams = Depends(pagination_params)) -> Page[IssueOut]:
    items, total = service.list_issues(access.session, access.principal.tenant_id, project_id, params)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/materials/issues", response_model=IssueOut, status_code=status.HTTP_201_CREATED)
def create_issue(
    project_id: uuid.UUID,
    payload: IssueCreate,
    access: TenantAccess = Depends(project_data_access("materials.stock_out")),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
) -> IssueOut:
    return service.create_issue(access.session, access.principal, project_id, payload, idempotency_key=idempotency_key)


@router.get("/projects/{project_id}/materials/issues/{issue_id}", response_model=IssueOut)
def get_issue(project_id: uuid.UUID, issue_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("materials.read"))) -> IssueOut:
    return service.get_issue(access.session, access.principal.tenant_id, project_id, issue_id)


@router.get("/projects/{project_id}/materials/returns", response_model=Page[ReturnOut])
def list_returns(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("materials.read")), params: PageParams = Depends(pagination_params)) -> Page[ReturnOut]:
    items, total = service.list_returns(access.session, access.principal.tenant_id, project_id, params)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/materials/returns", response_model=ReturnOut, status_code=status.HTTP_201_CREATED)
def create_return(project_id: uuid.UUID, payload: ReturnCreate, access: TenantAccess = Depends(project_data_access("materials.stock_out"))) -> ReturnOut:
    return service.create_return(access.session, access.principal, project_id, payload)


@router.get("/projects/{project_id}/materials/adjustments", response_model=Page[AdjustmentOut])
def list_adjustments(project_id: uuid.UUID, access: TenantAccess = Depends(project_data_access("materials.read")), params: PageParams = Depends(pagination_params)) -> Page[AdjustmentOut]:
    items, total = service.list_adjustments(access.session, access.principal.tenant_id, project_id, params)
    return build_page(items, total, params)


@router.post("/projects/{project_id}/materials/adjustments", response_model=AdjustmentOut, status_code=status.HTTP_201_CREATED)
def create_adjustment(project_id: uuid.UUID, payload: AdjustmentCreate, access: TenantAccess = Depends(project_data_access("materials.adjust"))) -> AdjustmentOut:
    return service.create_adjustment(access.session, access.principal, project_id, payload)
