"""Equipment, point, binding and construction record HTTP endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.core.pagination import Page, PageParams, build_page, pagination_params
from app.core.tenant_dependencies import (
    TenantAccess,
    project_access,
    project_access_by_row,
    row_project_id,
)
from app.modules.equipment import service
from app.modules.equipment.models import (
    ConstructionRecord,
    Equipment,
    EquipmentModel,
    EquipmentPointBinding,
    Location,
    LocationPoint,
)
from app.modules.equipment.schemas import (
    BindingCreate,
    BindingOut,
    ConstructionRecordCreate,
    ConstructionRecordOut,
    ConstructionRecordUpdate,
    EquipmentCreate,
    EquipmentImportResult,
    EquipmentImportRow,
    EquipmentModelCreate,
    EquipmentModelOut,
    EquipmentModelUpdate,
    EquipmentOut,
    EquipmentUpdate,
    LocationCreate,
    LocationOut,
    LocationUpdate,
    PointCreate,
    PointImportResult,
    PointImportRow,
    PointOut,
    PointUpdate,
    RecordRejectRequest,
    StatusTransitionRequest,
    StatusTransitionResult,
)

router = APIRouter(tags=["equipment"])


# --- Equipment ---------------------------------------------------------------

@router.get("/projects/{project_id}/equipment", response_model=Page[EquipmentOut])
def list_equipment(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("equipment.read")),
    params: PageParams = Depends(pagination_params),
    system_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=200),
) -> Page[EquipmentOut]:
    items, total = service.list_equipment(
        access.session,
        access.principal.tenant_id,
        project_id,
        system_id=system_id,
        status=status_filter,
        query=q,
        offset=params.offset,
        limit=params.limit,
    )
    return build_page(items, total, params)


@router.post(
    "/projects/{project_id}/equipment",
    response_model=EquipmentOut,
    status_code=status.HTTP_201_CREATED,
)
def create_equipment(
    project_id: uuid.UUID,
    payload: EquipmentCreate,
    access: TenantAccess = Depends(project_access("equipment.manage")),
) -> EquipmentOut:
    return service.create_equipment(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/projects/{project_id}/equipment/import", response_model=EquipmentImportResult)
def import_equipment(
    project_id: uuid.UUID,
    rows: list[EquipmentImportRow],
    access: TenantAccess = Depends(project_access("equipment.import")),
) -> EquipmentImportResult:
    return service.import_equipment(
        access.session,
        access.principal.tenant_id,
        project_id,
        rows,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/equipment/{equipment_id}", response_model=EquipmentOut)
def get_equipment(
    equipment_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="equipment_id",
            resource_type="equipment",
            label="Equipment",
            permission="equipment.read",
            resolve=row_project_id(Equipment),
        ),
    ),
) -> EquipmentOut:
    return service.get_equipment(access.session, access.principal.tenant_id, equipment_id)


@router.patch("/equipment/{equipment_id}", response_model=EquipmentOut)
def update_equipment(
    equipment_id: uuid.UUID,
    payload: EquipmentUpdate,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="equipment_id",
            resource_type="equipment",
            label="Equipment",
            permission="equipment.manage",
            resolve=row_project_id(Equipment),
        ),
    ),
) -> EquipmentOut:
    return service.update_equipment(
        access.session,
        access.principal.tenant_id,
        equipment_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/equipment/{equipment_id}/transitions", response_model=StatusTransitionResult)
def transition_equipment(
    equipment_id: uuid.UUID,
    payload: StatusTransitionRequest,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="equipment_id",
            resource_type="equipment",
            label="Equipment",
            permission="equipment.manage",
            resolve=row_project_id(Equipment),
        ),
    ),
) -> StatusTransitionResult:
    return service.transition_equipment(
        access.session,
        access.principal.tenant_id,
        equipment_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/equipment/{equipment_id}/bindings", response_model=list[BindingOut])
def list_bindings(
    equipment_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="equipment_id",
            resource_type="equipment",
            label="Equipment",
            permission="equipment.point.read",
            resolve=row_project_id(Equipment),
        ),
    ),
) -> list[BindingOut]:
    return service.list_bindings(access.session, access.principal.tenant_id, equipment_id)


@router.post(
    "/equipment/{equipment_id}/bindings",
    response_model=BindingOut,
    status_code=status.HTTP_201_CREATED,
)
def add_binding(
    equipment_id: uuid.UUID,
    payload: BindingCreate,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="equipment_id",
            resource_type="equipment",
            label="Equipment",
            permission="equipment.point.manage",
            resolve=row_project_id(Equipment),
        ),
    ),
) -> BindingOut:
    return service.add_binding(
        access.session,
        access.principal.tenant_id,
        equipment_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.delete("/bindings/{binding_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_binding(
    binding_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="binding_id",
            resource_type="binding",
            label="Binding",
            permission="equipment.point.manage",
            resolve=row_project_id(EquipmentPointBinding),
        ),
    ),
) -> None:
    service.remove_binding(
        access.session,
        access.principal.tenant_id,
        binding_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


# --- Points ------------------------------------------------------------------

@router.get("/projects/{project_id}/points", response_model=Page[PointOut])
def list_points(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("equipment.point.read")),
    params: PageParams = Depends(pagination_params),
    system_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=200),
) -> Page[PointOut]:
    items, total = service.list_points(
        access.session,
        access.principal.tenant_id,
        project_id,
        system_id=system_id,
        status=status_filter,
        query=q,
        offset=params.offset,
        limit=params.limit,
    )
    return build_page(items, total, params)


@router.post(
    "/projects/{project_id}/points",
    response_model=PointOut,
    status_code=status.HTTP_201_CREATED,
)
def create_point(
    project_id: uuid.UUID,
    payload: PointCreate,
    access: TenantAccess = Depends(project_access("equipment.point.manage")),
) -> PointOut:
    return service.create_point(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/projects/{project_id}/points/import", response_model=PointImportResult)
def import_points(
    project_id: uuid.UUID,
    rows: list[PointImportRow],
    access: TenantAccess = Depends(project_access("equipment.point.import")),
) -> PointImportResult:
    return service.import_points(
        access.session,
        access.principal.tenant_id,
        project_id,
        rows,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/points/{point_id}", response_model=PointOut)
def get_point(
    point_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="point_id",
            resource_type="point",
            label="Point",
            permission="equipment.point.read",
            resolve=row_project_id(LocationPoint),
        ),
    ),
) -> PointOut:
    return service.get_point(access.session, access.principal.tenant_id, point_id)


@router.patch("/points/{point_id}", response_model=PointOut)
def update_point(
    point_id: uuid.UUID,
    payload: PointUpdate,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="point_id",
            resource_type="point",
            label="Point",
            permission="equipment.point.manage",
            resolve=row_project_id(LocationPoint),
        ),
    ),
) -> PointOut:
    return service.update_point(
        access.session,
        access.principal.tenant_id,
        point_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/points/{point_id}/transitions", response_model=StatusTransitionResult)
def transition_point(
    point_id: uuid.UUID,
    payload: StatusTransitionRequest,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="point_id",
            resource_type="point",
            label="Point",
            permission="equipment.point.manage",
            resolve=row_project_id(LocationPoint),
        ),
    ),
) -> StatusTransitionResult:
    return service.transition_point(
        access.session,
        access.principal.tenant_id,
        point_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


# --- Construction records ----------------------------------------------------

@router.get(
    "/projects/{project_id}/construction-records",
    response_model=Page[ConstructionRecordOut],
)
def list_records(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("construction.record.read")),
    params: PageParams = Depends(pagination_params),
    point_id: uuid.UUID | None = Query(default=None),
    equipment_id: uuid.UUID | None = Query(default=None),
    task_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
) -> Page[ConstructionRecordOut]:
    items, total = service.list_records(
        access.session,
        access.principal.tenant_id,
        project_id,
        point_id=point_id,
        equipment_id=equipment_id,
        task_id=task_id,
        status=status_filter,
        offset=params.offset,
        limit=params.limit,
    )
    return build_page(items, total, params)


@router.post(
    "/projects/{project_id}/construction-records",
    response_model=ConstructionRecordOut,
    status_code=status.HTTP_201_CREATED,
)
def create_record(
    project_id: uuid.UUID,
    payload: ConstructionRecordCreate,
    access: TenantAccess = Depends(project_access("construction.record.manage")),
    as_draft: bool = Query(default=False),
) -> ConstructionRecordOut:
    return service.create_record(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
        as_draft=as_draft,
    )


@router.patch("/construction-records/{record_id}", response_model=ConstructionRecordOut)
def update_record(
    record_id: uuid.UUID,
    payload: ConstructionRecordUpdate,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="record_id",
            resource_type="construction_record",
            label="ConstructionRecord",
            permission="construction.record.manage",
            resolve=row_project_id(ConstructionRecord),
        ),
    ),
) -> ConstructionRecordOut:
    return service.update_record(
        access.session,
        access.principal.tenant_id,
        record_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post(
    "/construction-records/{record_id}/transitions",
    response_model=StatusTransitionResult,
)
def transition_record(
    record_id: uuid.UUID,
    payload: StatusTransitionRequest,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="record_id",
            resource_type="construction_record",
            label="ConstructionRecord",
            permission="construction.record.manage",
            resolve=row_project_id(ConstructionRecord),
        ),
    ),
) -> StatusTransitionResult:
    return service.transition_record(
        access.session,
        access.principal.tenant_id,
        record_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post(
    "/construction-records/{record_id}/submit",
    response_model=ConstructionRecordOut,
)
def submit_record(
    record_id: uuid.UUID,
    payload: StatusTransitionRequest | None = None,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="record_id",
            resource_type="construction_record",
            label="ConstructionRecord",
            permission="construction.record.manage",
            resolve=row_project_id(ConstructionRecord),
        ),
    ),
) -> ConstructionRecordOut:
    body = payload or StatusTransitionRequest(to_status="submitted")
    return service.submit_record(
        access.session,
        access.principal.tenant_id,
        record_id,
        reason=body.reason,
        version=body.version,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post(
    "/construction-records/{record_id}/confirm",
    response_model=ConstructionRecordOut,
)
def confirm_record(
    record_id: uuid.UUID,
    payload: StatusTransitionRequest | None = None,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="record_id",
            resource_type="construction_record",
            label="ConstructionRecord",
            permission="construction.record.confirm",
            resolve=row_project_id(ConstructionRecord),
        ),
    ),
) -> ConstructionRecordOut:
    body = payload or StatusTransitionRequest(to_status="confirmed")
    return service.confirm_record(
        access.session,
        access.principal.tenant_id,
        record_id,
        reason=body.reason,
        version=body.version,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
        allow_self_review="construction.task.review" in access.principal.permissions,
    )


@router.post(
    "/construction-records/{record_id}/reject",
    response_model=ConstructionRecordOut,
)
def reject_record(
    record_id: uuid.UUID,
    payload: RecordRejectRequest,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="record_id",
            resource_type="construction_record",
            label="ConstructionRecord",
            permission="construction.record.confirm",
            resolve=row_project_id(ConstructionRecord),
        ),
    ),
) -> ConstructionRecordOut:
    return service.reject_record(
        access.session,
        access.principal.tenant_id,
        record_id,
        reason=payload.reason,
        version=payload.version,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


# --- Equipment models --------------------------------------------------------

@router.get("/projects/{project_id}/equipment-models", response_model=Page[EquipmentModelOut])
def list_equipment_models(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("equipment.model.read")),
    params: PageParams = Depends(pagination_params),
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=200),
) -> Page[EquipmentModelOut]:
    items, total = service.list_equipment_models(
        access.session,
        access.principal.tenant_id,
        project_id,
        status=status_filter,
        query=q,
        offset=params.offset,
        limit=params.limit,
    )
    return build_page(items, total, params)


@router.post(
    "/projects/{project_id}/equipment-models",
    response_model=EquipmentModelOut,
    status_code=status.HTTP_201_CREATED,
)
def create_equipment_model(
    project_id: uuid.UUID,
    payload: EquipmentModelCreate,
    access: TenantAccess = Depends(project_access("equipment.model.manage")),
) -> EquipmentModelOut:
    return service.create_equipment_model(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/equipment-models/{model_id}", response_model=EquipmentModelOut)
def get_equipment_model(
    model_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="model_id",
            resource_type="equipment_model",
            label="Equipment model",
            permission="equipment.model.read",
            resolve=row_project_id(EquipmentModel),
        ),
    ),
) -> EquipmentModelOut:
    return service.get_equipment_model(access.session, access.principal.tenant_id, model_id)


@router.patch("/equipment-models/{model_id}", response_model=EquipmentModelOut)
def update_equipment_model(
    model_id: uuid.UUID,
    payload: EquipmentModelUpdate,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="model_id",
            resource_type="equipment_model",
            label="Equipment model",
            permission="equipment.model.manage",
            resolve=row_project_id(EquipmentModel),
        ),
    ),
) -> EquipmentModelOut:
    return service.update_equipment_model(
        access.session,
        access.principal.tenant_id,
        model_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.delete("/equipment-models/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_equipment_model(
    model_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="model_id",
            resource_type="equipment_model",
            label="Equipment model",
            permission="equipment.model.manage",
            resolve=row_project_id(EquipmentModel),
        ),
    ),
) -> None:
    service.delete_equipment_model(
        access.session,
        access.principal.tenant_id,
        model_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


# --- Locations ---------------------------------------------------------------

@router.get("/projects/{project_id}/locations", response_model=Page[LocationOut])
def list_locations(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("location.read")),
    params: PageParams = Depends(pagination_params),
    status_filter: str | None = Query(default=None, alias="status"),
) -> Page[LocationOut]:
    items, total = service.list_locations(
        access.session,
        access.principal.tenant_id,
        project_id,
        status=status_filter,
        offset=params.offset,
        limit=params.limit,
    )
    return build_page(items, total, params)


@router.post(
    "/projects/{project_id}/locations",
    response_model=LocationOut,
    status_code=status.HTTP_201_CREATED,
)
def create_location(
    project_id: uuid.UUID,
    payload: LocationCreate,
    access: TenantAccess = Depends(project_access("location.manage")),
) -> LocationOut:
    return service.create_location(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/locations/{location_id}", response_model=LocationOut)
def get_location(
    location_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="location_id",
            resource_type="location",
            label="Location",
            permission="location.read",
            resolve=row_project_id(Location),
        ),
    ),
) -> LocationOut:
    return service.get_location(access.session, access.principal.tenant_id, location_id)


@router.patch("/locations/{location_id}", response_model=LocationOut)
def update_location(
    location_id: uuid.UUID,
    payload: LocationUpdate,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="location_id",
            resource_type="location",
            label="Location",
            permission="location.manage",
            resolve=row_project_id(Location),
        ),
    ),
) -> LocationOut:
    return service.update_location(
        access.session,
        access.principal.tenant_id,
        location_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.delete("/locations/{location_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_location(
    location_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="location_id",
            resource_type="location",
            label="Location",
            permission="location.manage",
            resolve=row_project_id(Location),
        ),
    ),
) -> None:
    service.delete_location(
        access.session,
        access.principal.tenant_id,
        location_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
