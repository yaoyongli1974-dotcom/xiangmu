"""Unit tests for the RBAC catalog and password policy."""

from __future__ import annotations

import pytest

from app.core.errors import UnauthorizedError, ValidationError
from app.core.security import (
    create_access_token,
    decode_token,
    hash_password,
    password_scheme,
    validate_password,
    verify_password,
)
from app.modules.tenancy.catalog import (
    ALL_PERMISSION_CODES,
    BUILTIN_ROLES,
    PERMISSIONS,
)


def test_permission_catalog_codes_are_unique() -> None:
    codes = [code for code, _, _ in PERMISSIONS]
    assert len(codes) == len(set(codes))
    assert ALL_PERMISSION_CODES == set(codes)


def test_builtin_roles_are_unique_and_valid() -> None:
    codes = [role.code for role in BUILTIN_ROLES]
    assert len(codes) == len(set(codes))
    assert {
        "tenant_owner",
        "tenant_admin",
        "project_manager",
        "quality_inspector",
        "member",
        "viewer",
    } == set(codes)
    for role in BUILTIN_ROLES:
        assert role.scope in {"tenant", "project"}
        assert set(role.permissions) <= ALL_PERMISSION_CODES


def test_owner_and_admin_have_every_permission() -> None:
    by_code = {role.code: role for role in BUILTIN_ROLES}
    for code in ("tenant_owner", "tenant_admin"):
        assert set(by_code[code].permissions) == ALL_PERMISSION_CODES


def test_member_role_is_read_mostly() -> None:
    member = {role.code: role for role in BUILTIN_ROLES}["member"]
    assert "project.read" in member.permissions
    assert "project.create" not in member.permissions
    assert "role.manage" not in member.permissions
    assert "audit.read" not in member.permissions


def test_password_hash_roundtrip() -> None:
    hashed = hash_password("Passw0rd123")
    assert hashed != "Passw0rd123"
    assert verify_password("Passw0rd123", hashed)
    assert not verify_password("WrongPass123", hashed)


def test_password_policy() -> None:
    validate_password("Passw0rd123")
    with pytest.raises(ValidationError):
        validate_password("short1")
    with pytest.raises(ValidationError):
        validate_password("allletters")
    with pytest.raises(ValidationError):
        validate_password("12345678")


def test_access_token_roundtrip() -> None:
    user_id = __import__("uuid").uuid4()
    membership_id = __import__("uuid").uuid4()
    tenant_id = __import__("uuid").uuid4()
    jti = __import__("uuid").uuid4()
    token, _ = create_access_token(
        user_id=user_id, membership_id=membership_id, tenant_id=tenant_id, jti=jti
    )
    payload = decode_token(token, expected_type="access")
    assert payload["sub"] == str(user_id)
    assert payload["tid"] == str(tenant_id)
    assert payload["jti"] == str(jti)
    with pytest.raises(UnauthorizedError):
        decode_token(token, expected_type="refresh")


def test_password_scheme_documented() -> None:
    assert password_scheme() in {"bcrypt", "pbkdf2_sha256"}
