"""Workbench HTTP endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.tenant_dependencies import TenantAccess, tenant_access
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
