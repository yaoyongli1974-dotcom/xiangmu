"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.config import settings
from app.core.db import engine
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.security import password_scheme
from app.core.tenant_middleware import RequestContextMiddleware
from app.modules.audit.router import router as audit_router
from app.modules.documents.router import router as documents_router
from app.modules.identity.router import auth_router, membership_router
from app.modules.organization.router import router as organizations_router
from app.modules.project.router import router as projects_router
from app.modules.tenancy.router import (
    permission_router,
    role_router,
    tenant_router,
)

API_PREFIX = "/api/v1"


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(
        title="Xiangmu Backend",
        version="0.1.0",
        description="Multi-tenant project delivery platform core API",
    )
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
        audit_router,
        documents_router,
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
    def readyz() -> dict[str, object] | JSONResponse:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except Exception as exc:  # pragma: no cover - depends on DB availability
            return JSONResponse(
                status_code=503, content={"status": "unavailable", "detail": str(exc)}
            )
        return {"status": "ready"}

    @app.get("/api/v1/version", tags=["health"])
    def version() -> dict[str, object]:
        return {"name": app.title, "version": app.version, "api": API_PREFIX}

    @app.get("/health", include_in_schema=False)
    def health_alias() -> dict[str, object]:
        return healthz()

    return app


app = create_app()
