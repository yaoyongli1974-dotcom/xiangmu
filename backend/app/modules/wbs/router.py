"""WBS HTTP endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from app.core.tenant_dependencies import (
    TenantAccess,
    project_access,
    project_access_by_row,
    row_project_id,
)
from app.modules.wbs import service
from app.modules.wbs.models import WBSNode
from app.modules.wbs.schemas import (
    WBSArchiveRequest,
    WBSHistoryOut,
    WBSNodeCreate,
    WBSNodeMove,
    WBSNodeOut,
    WBSNodeUpdate,
)

router = APIRouter(tags=["wbs"])


@router.get("/projects/{project_id}/wbs/tree", response_model=list[WBSNodeOut])
def get_tree(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("wbs.read")),
) -> list[WBSNodeOut]:
    return service.list_tree(access.session, access.principal.tenant_id, project_id)


@router.post(
    "/projects/{project_id}/wbs/nodes",
    response_model=WBSNodeOut,
    status_code=status.HTTP_201_CREATED,
)
def create_node(
    project_id: uuid.UUID,
    payload: WBSNodeCreate,
    access: TenantAccess = Depends(project_access("wbs.manage")),
) -> WBSNodeOut:
    return service.create_node(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/wbs/nodes/{node_id}", response_model=WBSNodeOut)
def get_node(
    node_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="node_id",
            resource_type="wbs_node",
            label="WBSNode",
            permission="wbs.read",
            resolve=row_project_id(WBSNode),
        ),
    ),
) -> WBSNodeOut:
    project_id = service._project_of_node(
        access.session, access.principal.tenant_id, node_id
    )
    node = service._get_node(
        access.session, access.principal.tenant_id, project_id, node_id
    )
    return service._node_out(node)


@router.get("/wbs/nodes/{node_id}/subtree", response_model=WBSNodeOut)
def get_subtree(
    node_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="node_id",
            resource_type="wbs_node",
            label="WBSNode",
            permission="wbs.read",
            resolve=row_project_id(WBSNode),
        ),
    ),
) -> WBSNodeOut:
    project_id = service._project_of_node(
        access.session, access.principal.tenant_id, node_id
    )
    return service.list_subtree(
        access.session, access.principal.tenant_id, project_id, node_id
    )


@router.get("/wbs/nodes/{node_id}/path", response_model=list[WBSNodeOut])
def get_path(
    node_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="node_id",
            resource_type="wbs_node",
            label="WBSNode",
            permission="wbs.read",
            resolve=row_project_id(WBSNode),
        ),
    ),
) -> list[WBSNodeOut]:
    project_id = service._project_of_node(
        access.session, access.principal.tenant_id, node_id
    )
    return service.node_path(
        access.session, access.principal.tenant_id, project_id, node_id
    )


@router.patch("/wbs/nodes/{node_id}", response_model=WBSNodeOut)
def update_node(
    node_id: uuid.UUID,
    payload: WBSNodeUpdate,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="node_id",
            resource_type="wbs_node",
            label="WBSNode",
            permission="wbs.manage",
            resolve=row_project_id(WBSNode),
        ),
    ),
) -> WBSNodeOut:
    project_id = service._project_of_node(
        access.session, access.principal.tenant_id, node_id
    )
    return service.update_node(
        access.session,
        access.principal.tenant_id,
        project_id,
        node_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/wbs/nodes/{node_id}/move", response_model=WBSNodeOut)
def move_node(
    node_id: uuid.UUID,
    payload: WBSNodeMove,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="node_id",
            resource_type="wbs_node",
            label="WBSNode",
            permission="wbs.manage",
            resolve=row_project_id(WBSNode),
        ),
    ),
) -> WBSNodeOut:
    project_id = service._project_of_node(
        access.session, access.principal.tenant_id, node_id
    )
    return service.move_node(
        access.session,
        access.principal.tenant_id,
        project_id,
        node_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/wbs/nodes/{node_id}/archive", response_model=WBSNodeOut)
def archive_node(
    node_id: uuid.UUID,
    payload: WBSArchiveRequest,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="node_id",
            resource_type="wbs_node",
            label="WBSNode",
            permission="wbs.manage",
            resolve=row_project_id(WBSNode),
        ),
    ),
) -> WBSNodeOut:
    project_id = service._project_of_node(
        access.session, access.principal.tenant_id, node_id
    )
    return service.archive_node(
        access.session,
        access.principal.tenant_id,
        project_id,
        node_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/wbs/nodes/{node_id}/history", response_model=list[WBSHistoryOut])
def get_history(
    node_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="node_id",
            resource_type="wbs_node",
            label="WBSNode",
            permission="wbs.read",
            resolve=row_project_id(WBSNode),
        ),
    ),
) -> list[WBSHistoryOut]:
    project_id = service._project_of_node(
        access.session, access.principal.tenant_id, node_id
    )
    return service.list_history(
        access.session, access.principal.tenant_id, project_id, node_id
    )
