"""Request metadata used to enrich audit events."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AuditContext:
    request_id: str | None = None
    source_ip: str | None = None
    user_agent: str | None = None


_audit_context: ContextVar[AuditContext | None] = ContextVar(
    "audit_context", default=None
)


def set_audit_context(context: AuditContext) -> None:
    _audit_context.set(context)


def current_audit_context() -> AuditContext:
    return _audit_context.get() or AuditContext()


def clear_audit_context() -> None:
    _audit_context.set(None)
