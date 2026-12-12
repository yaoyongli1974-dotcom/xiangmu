"""ContextVar based tenant context.

The context is request/task scoped and is populated from a *verified* JWT at the
HTTP boundary. Business code calls ``require_context`` when it needs a tenant
and is never allowed to infer the tenant from client supplied data.
"""

from __future__ import annotations

from contextvars import ContextVar, Token
from dataclasses import dataclass
from uuid import UUID

from app.core.errors import TenantContextMissingError


@dataclass(frozen=True, slots=True)
class TenantContext:
    tenant_id: UUID
    user_id: UUID | None = None
    membership_id: UUID | None = None
    request_id: str | None = None


_context: ContextVar[TenantContext | None] = ContextVar("tenant_context", default=None)


def set_context(context: TenantContext) -> Token[TenantContext | None]:
    return _context.set(context)


def replace_context(context: TenantContext) -> None:
    """Update the context without exposing the token (used for tenant switching)."""
    _context.set(context)


def reset_context(token: Token[TenantContext | None]) -> None:
    _context.reset(token)


def clear_context() -> None:
    _context.set(None)


def current() -> TenantContext | None:
    return _context.get()


def require_context() -> TenantContext:
    context = _context.get()
    if context is None:
        raise TenantContextMissingError()
    return context


def current_tenant_id() -> UUID | None:
    context = _context.get()
    return context.tenant_id if context else None
