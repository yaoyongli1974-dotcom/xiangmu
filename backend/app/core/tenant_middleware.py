"""Request correlation middleware.

Generates/accepts ``X-Request-ID``, binds logging + audit context, clears the
tenant ContextVar at the end of every request and emits one JSON access log.
"""

from __future__ import annotations

import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core import tenant_context
from app.core.audit_context import AuditContext, clear_audit_context, set_audit_context
from app.core.logging import bind_log_context, request_id_var


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        request_id = headers.get("x-request-id") or uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        token = request_id_var.set(request_id)
        tenant_context.clear_context()

        client = scope.get("client")
        ip = client[0] if client else None
        set_audit_context(
            AuditContext(
                request_id=request_id,
                source_ip=ip,
                user_agent=headers.get("user-agent"),
            )
        )
        bind_log_context(request_id=request_id)

        started = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                response_headers = MutableHeaders(scope=message)
                response_headers.append("X-Request-ID", request_id)
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            tenant_context.clear_context()
            clear_audit_context()
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            import logging

            logging.getLogger("app.request").info(
                "request.complete",
                extra={
                    "extra_fields": {
                        "method": scope.get("method"),
                        "path": scope.get("path"),
                        "status": status_code,
                        "duration_ms": duration_ms,
                    }
                },
            )
            request_id_var.reset(token)
