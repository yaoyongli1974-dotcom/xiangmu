"""Tenant-scoped GC administration endpoints.

Physical reclamation is never reachable from ordinary business APIs: every
route requires the ``gc.admin`` permission, execution is explicit, and the
default discovery path only creates candidates (dry-run by construction).
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.tenant_dependencies import TenantAccess, tenant_access
from app.modules.gc import service
from app.modules.gc.schemas import (
    GcBatchRequest,
    GcCancelRequest,
    GcJobOut,
    GcScanRequest,
    ReconcileRequest,
)

router = APIRouter(prefix="/gc", tags=["gc"])


@router.post("/scan")
def scan(
    payload: GcScanRequest,
    access: TenantAccess = Depends(tenant_access("gc.admin")),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project_id = uuid.UUID(payload.project_id) if payload.project_id else None
    return service.discover_candidates(
        session,
        access.principal.tenant_id,
        grace_days=payload.grace_days,
        project_id=project_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/dry-run", response_model=list[GcJobOut])
def dry_run(
    payload: GcBatchRequest,
    access: TenantAccess = Depends(tenant_access("gc.admin")),
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    return service.dry_run(session, access.principal.tenant_id, limit=payload.limit)


@router.post("/enqueue")
def enqueue(
    payload: GcBatchRequest,
    access: TenantAccess = Depends(tenant_access("gc.admin")),
    session: Session = Depends(get_session),
) -> dict[str, int]:
    count = service.enqueue(
        session,
        access.principal.tenant_id,
        limit=payload.limit,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
    return {"enqueued": count}


@router.post("/execute")
def execute(
    payload: GcBatchRequest,
    access: TenantAccess = Depends(tenant_access("gc.admin")),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    return service.execute(
        session,
        access.principal.tenant_id,
        worker=f"api:{access.principal.user_id}",
        limit=payload.limit,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/report")
def report(
    access: TenantAccess = Depends(tenant_access("gc.admin")),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    return service.report(session, access.principal.tenant_id)


@router.post("/reconcile")
def reconcile(
    payload: ReconcileRequest,
    access: TenantAccess = Depends(tenant_access("gc.admin")),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    from app.modules.documents.reconcile import reconcile_storage

    report = reconcile_storage(
        session,
        access.principal.tenant_id,
        repair=payload.repair,
        allow_orphan_delete=payload.allow_orphan_delete,
        stale_tmp_seconds=payload.stale_tmp_seconds,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
    return report.to_dict()


@router.get("/runs")
def runs(
    access: TenantAccess = Depends(tenant_access("gc.admin")),
    session: Session = Depends(get_session),
    limit: int = 20,
) -> list[dict[str, Any]]:
    return service.last_runs(session, access.principal.tenant_id, limit=min(max(limit, 1), 100))


@router.post("/jobs/{job_id}/cancel")
def cancel(
    job_id: uuid.UUID,
    payload: GcCancelRequest,
    access: TenantAccess = Depends(tenant_access("gc.admin")),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    return service.cancel(
        session,
        access.principal.tenant_id,
        job_id,
        reason=payload.reason,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
