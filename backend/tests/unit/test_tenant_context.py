"""Unit tests for the ContextVar tenant context."""

from __future__ import annotations

import uuid

import pytest

from app.core.errors import TenantContextMissingError
from app.core.tenant_context import (
    TenantContext,
    clear_context,
    current,
    replace_context,
    require_context,
    reset_context,
    set_context,
)


def _context(tenant_id: uuid.UUID | None = None) -> TenantContext:
    return TenantContext(
        tenant_id=tenant_id or uuid.uuid4(),
        user_id=uuid.uuid4(),
        membership_id=uuid.uuid4(),
    )


def test_require_context_without_value_raises() -> None:
    clear_context()
    assert current() is None
    with pytest.raises(TenantContextMissingError) as excinfo:
        require_context()
    assert excinfo.value.code == "tenant_context_missing"
    assert excinfo.value.status_code == 500


def test_set_and_reset_context_roundtrip() -> None:
    clear_context()
    ctx = _context()
    token = set_context(ctx)
    assert require_context() is ctx
    reset_context(token)
    assert current() is None


def test_nested_contexts_reset_in_order() -> None:
    clear_context()
    outer = _context()
    inner = _context()
    outer_token = set_context(outer)
    inner_token = set_context(inner)
    assert require_context().tenant_id == inner.tenant_id
    reset_context(inner_token)
    assert require_context().tenant_id == outer.tenant_id
    reset_context(outer_token)
    assert current() is None


def test_replace_and_clear() -> None:
    clear_context()
    set_context(_context())
    replacement = _context()
    replace_context(replacement)
    assert require_context().tenant_id == replacement.tenant_id
    clear_context()
    assert current() is None
