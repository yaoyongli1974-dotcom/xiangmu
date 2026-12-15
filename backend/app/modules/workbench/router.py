"""Workbench HTTP endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends

from app.core.tenant_dependencies import TenantAccess, project_access, tenant_access
from app.modules.workbench import service

router = APIRouter(prefix="/workbench", tags=["workbench"])


@router.get("/summary")
def workbench_summary(
    access: TenantAccess = Depends(tenant_access("workbench.read")),
) -> dict[str, object]:
    return service.workbench_summary(
        access.session,
        access.principal.tenant_id,
        access.principal.user_id,
    )


@router.get("/projects/{project_id}/execution")
def project_execution(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("workbench.read")),
) -> dict[str, object]:
    return service.execution_summary(
        access.session,
        access.principal.tenant_id,
        project_id,
        access.principal.user_id,
    )


@router.get("/projects/{project_id}")
def project_summary(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("workbench.read")),
) -> dict[str, object]:
    return service.project_summary(
        access.session,
        access.principal.tenant_id,
        project_id,
    )
