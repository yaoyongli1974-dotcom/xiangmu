"""Application error hierarchy and unified JSON error responses."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import current_request_id

logger = logging.getLogger(__name__)


class AppError(Exception):
    code = "internal_error"
    status_code = 500
    message = "Internal server error"

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message or self.message)
        if code:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.message = message or self.message
        self.details = details


class UnauthorizedError(AppError):
    code = "unauthorized"
    status_code = 401
    message = "Authentication required"


class ForbiddenError(AppError):
    code = "forbidden"
    status_code = 403
    message = "Permission denied"


class NotFoundError(AppError):
    code = "not_found"
    status_code = 404
    message = "Resource not found"


class ConflictError(AppError):
    code = "conflict"
    status_code = 409
    message = "Resource conflict"


class ValidationError(AppError):
    code = "validation_error"
    status_code = 422
    message = "Invalid request"


class RateLimitedError(AppError):
    code = "rate_limited"
    status_code = 429
    message = "Too many attempts, try again later"


class TenantContextMissingError(AppError):
    code = "tenant_context_missing"
    status_code = 500
    message = "Tenant context is required for this operation"


def _error_payload(code: str, message: str, details: Any = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "code": code,
        "message": message,
        "request_id": current_request_id(),
    }
    if details is not None:
        payload["details"] = details
    return payload


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        headers: dict[str, str] = {}
        retry_after = getattr(exc, "retry_after_seconds", None)
        if retry_after:
            headers["Retry-After"] = str(int(retry_after))
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(exc.code, exc.message, exc.details),
            headers=headers or None,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # ``exc.errors()`` may carry raw exception objects in ``ctx`` (e.g. a
        # model validator raising ``ValueError``); coerce them so the payload is
        # always JSON-serialisable.
        details = []
        for item in exc.errors():
            safe = {key: value for key, value in item.items() if key != "ctx"}
            ctx = item.get("ctx")
            if ctx:
                safe["ctx"] = {key: str(value) for key, value in ctx.items()}
            details.append(safe)
        return JSONResponse(
            status_code=422,
            content=_error_payload("validation_error", "Invalid request", details),
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content=_error_payload("internal_error", "Internal server error"),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {
            401: "unauthorized",
            403: "forbidden",
            404: "not_found",
            405: "method_not_allowed",
        }.get(exc.status_code, "http_error")
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(code, str(exc.detail)),
        )
