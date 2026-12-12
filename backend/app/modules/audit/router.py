"""Audit schemas and read-only router."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict

from app.core.pagination import Page, PageParams, build_page, pagination_params
from app.core.tenant_dependencies import TenantAccess, tenant_access
from app.modules.audit.service import query_events

router = APIRouter(tags=["audit"])


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: uuid.UUID
    actor_user_id: uuid.UUID | None
    actor_membership_id: uuid.UUID | None
    action: str
    resource_type: str
    resource_id: uuid.UUID | None
    result: str
    occurred_at: datetime
    request_id: str | None
    source_ip: str | None
    user_agent: str | None
    reason: str | None
    event_metadata: dict[str, Any]


@router.get("/audit", response_model=Page[AuditEventOut])
def list_audit(
    access: TenantAccess = Depends(tenant_access("audit.read")),
    params: PageParams = Depends(pagination_params),
    action: str | None = None,
    resource_type: str | None = None,
    resource_id: uuid.UUID | None = None,
    result: str | None = None,
    permission: str | None = None,
    occurred_from: datetime | None = Query(default=None),
    occurred_to: datetime | None = Query(default=None),
) -> Page[AuditEventOut]:
    items, total = query_events(
        access.session,
        tenant_id=access.principal.tenant_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        result=result,
        permission=permission,
        occurred_from=occurred_from,
        occurred_to=occurred_to,
        offset=params.offset,
        limit=params.limit,
    )
    return build_page([AuditEventOut.model_validate(item) for item in items], total, params)
