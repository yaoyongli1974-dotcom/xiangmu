"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.config import settings
from app.core.db import engine
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.redis import close_redis, init_redis
from app.core.security import password_scheme
from app.core.tenant_middleware import RequestContextMiddleware
from app.modules.attachments.router import router as attachments_router
from app.modules.audit.router import router as audit_router
from app.modules.budget.router import router as budget_router
from app.modules.commissioning.router import router as commissioning_router
from app.modules.contracts.router import router as contracts_router
from app.modules.cost.quadrants_router import router as cost_quadrants_router
from app.modules.cost.router import router as cost_router
from app.modules.documents.router import router as documents_router
from app.modules.engineering.router import router as engineering_router
from app.modules.equipment.router import router as equipment_router
from app.modules.gc.router import router as gc_router
from app.modules.identity.router import auth_router, membership_router
from app.modules.issues.router import router as issues_router
from app.modules.labor.router import router as labor_router
from app.modules.materials.router import router as materials_router
from app.modules.organization.router import router as organizations_router
from app.modules.partners.router import router as partners_router
from app.modules.payables.router import router as payables_router
from app.modules.procurement.router import router as procurement_router
from app.modules.project.router import router as projects_router
from app.modules.quantity.router import router as quantities_router
from app.modules.subcontract.router import router as subcontract_router
from app.modules.tasks.router import router as tasks_router
from app.modules.tenancy.router import (
    permission_router,
    role_router,
    tenant_router,
)
from app.modules.wbs.router import router as wbs_router
from app.modules.workbench.business_router import (
    business_router,
    cash_router,
    enterprise_router,
)
from app.modules.workbench.cost_summary_router import router as workbench_v010_router
from app.modules.workbench.router import router as workbench_router

API_PREFIX = "/api/v1"
logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(
        title="Xiangmu Backend",
        version="0.11.1",
        description="Multi-tenant project delivery platform core API",
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        init_redis()
        try:
            yield
        finally:
            await close_redis()

    app.router.lifespan_context = lifespan
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    register_error_handlers(app)

    for router in (
        auth_router,
        membership_router,
        tenant_router,
        role_router,
        permission_router,
        organizations_router,
        projects_router,
        quantities_router,
        tasks_router,
        wbs_router,
        issues_router,
        engineering_router,
        equipment_router,
        workbench_router,
        audit_router,
        documents_router,
        attachments_router,
        commissioning_router,
        gc_router,
        contracts_router,
        cost_router,
        cost_quadrants_router,
        partners_router,
        budget_router,
        procurement_router,
        subcontract_router,
        materials_router,
        labor_router,
        payables_router,
        workbench_v010_router,
        enterprise_router,
        business_router,
        cash_router,
    ):
        app.include_router(router, prefix=API_PREFIX)

    @app.get("/healthz", tags=["health"])
    def healthz() -> dict[str, object]:
        return {
            "status": "ok",
            "env": settings.env,
            "version": app.version,
            "password_scheme": password_scheme(),
        }

    @app.get("/readyz", tags=["health"], response_model=None)
    async def readyz() -> dict[str, object] | JSONResponse:
        from app.core.redis import ping_redis

        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except Exception:  # pragma: no cover - depends on DB availability
            logger.exception("readiness database check failed")
            return JSONResponse(status_code=503, content={"status": "unavailable", "db": "down"})
        redis_ok = await ping_redis()
        if settings.redis_url and not redis_ok:
            return JSONResponse(
                status_code=503,
                content={"status": "degraded", "db": "ok", "redis": "down"},
            )
        return {
            "status": "ready",
            "db": "ok",
            "redis": "ok" if settings.redis_url else "disabled",
        }

    @app.get("/api/v1/version", tags=["health"])
    def version() -> dict[str, object]:
        return {"name": app.title, "version": app.version, "api": API_PREFIX}

    @app.get("/health", include_in_schema=False)
    def health_alias() -> dict[str, object]:
        return healthz()

    return app


app = create_app()
