"""Audit change-diff helpers (v0.3.1).

Produce compact, sensitive-field-safe before/after diffs for update audits so
the audit trail records exactly which fields changed, with the actual values.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

# Field names (case-insensitive substring) never written to audit metadata.
_SENSITIVE_TOKENS = (
    "password",
    "passwd",
    "secret",
    "token",
    "credential",
    "private_key",
    "api_key",
    "signature",
    "signed_url",
    "authorization",
)

_REDACTED = "***redacted***"


def is_sensitive(field: str) -> bool:
    lowered = field.lower()
    return any(token in lowered for token in _SENSITIVE_TOKENS)


def _serialize(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def build_diff(
    before: dict[str, Any], after: dict[str, Any]
) -> tuple[list[str], dict[str, Any], dict[str, Any]]:
    """Return ``(changed_fields, before_changes, after_changes)``.

    Only fields whose value actually changed are included; sensitive fields are
    redacted (their presence is signalled but the value is not recorded).
    """
    changed: list[str] = []
    before_out: dict[str, Any] = {}
    after_out: dict[str, Any] = {}
    for field, new_value in after.items():
        old_value = before.get(field)
        if old_value == new_value:
            continue
        changed.append(field)
        if is_sensitive(field):
            before_out[field] = _REDACTED
            after_out[field] = _REDACTED
        else:
            before_out[field] = _serialize(old_value)
            after_out[field] = _serialize(new_value)
    return changed, before_out, after_out
