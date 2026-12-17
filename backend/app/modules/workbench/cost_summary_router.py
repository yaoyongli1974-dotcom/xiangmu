from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query

from app.core.tenant_dependencies import TenantAccess
from app.modules.v010_scope import project_data_access
from app.modules.workbench.cost_summary import project_business_summary

router = APIRouter(tags=["workbench-business"])


@router.get("/projects/{project_id}/business-summary")
def business_summary(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_data_access("business.read")),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
) -> dict[str, Any]:
    return project_business_summary(access.session, access.principal.tenant_id, project_id, date_from=date_from, date_to=date_to)
