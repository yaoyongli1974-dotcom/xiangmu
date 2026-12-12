"""Password hashing, JWT access/refresh tokens and password policy.

bcrypt through passlib is the primary scheme. bcrypt 4.x on Python 3.13 is
verified at import time; if the native backend is unavailable the context falls
back to ``pbkdf2_sha256`` so the service still starts (documented in README and
reported by the health endpoint).
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from passlib.context import CryptContext
from passlib.exc import UnknownHashError

from app.core.config import settings
from app.core.errors import UnauthorizedError, ValidationError

_BCRYPT_AVAILABLE = True
try:  # pragma: no cover - depends on the host interpreter/wheel
    _probe = CryptContext(schemes=["bcrypt"], deprecated="auto")
    _probe.verify("probe", _probe.hash("probe", rounds=4))
    _context = _probe
except Exception:
    _BCRYPT_AVAILABLE = False
    _context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")

PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128
_PASSWORD_RE = re.compile(r"^(?=.*[A-Za-z])(?=.*\d).+$")


def password_scheme() -> str:
    return "bcrypt" if _BCRYPT_AVAILABLE else "pbkdf2_sha256"


def validate_password(password: str) -> None:
    if len(password) < PASSWORD_MIN_LENGTH:
        raise ValidationError(f"Password must be at least {PASSWORD_MIN_LENGTH} characters")
    if len(password) > PASSWORD_MAX_LENGTH:
        raise ValidationError(f"Password must be at most {PASSWORD_MAX_LENGTH} characters")
    if not _PASSWORD_RE.match(password):
        raise ValidationError("Password must contain at least one letter and one digit")


def hash_password(password: str) -> str:
    if _BCRYPT_AVAILABLE:
        return _context.hash(password, rounds=settings.bcrypt_rounds)
    return _context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _context.verify(password, password_hash)
    except (UnknownHashError, ValueError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _context.needs_update(password_hash)


def create_token(
    *,
    token_type: str,
    user_id: uuid.UUID,
    membership_id: uuid.UUID,
    tenant_id: uuid.UUID,
    jti: uuid.UUID,
    ttl_seconds: int,
    family: uuid.UUID | None = None,
) -> tuple[str, datetime]:
    issued_at = datetime.now(UTC)
    expires_at = issued_at + timedelta(seconds=ttl_seconds)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "mbr": str(membership_id),
        "tid": str(tenant_id),
        "jti": str(jti),
        "fam": str(family or jti),
        "typ": token_type,
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, expires_at


def create_access_token(
    *, user_id: uuid.UUID, membership_id: uuid.UUID, tenant_id: uuid.UUID, jti: uuid.UUID
) -> tuple[str, datetime]:
    return create_token(
        token_type="access",
        user_id=user_id,
        membership_id=membership_id,
        tenant_id=tenant_id,
        jti=jti,
        ttl_seconds=settings.jwt_ttl,
    )


def create_refresh_token(
    *,
    user_id: uuid.UUID,
    membership_id: uuid.UUID,
    tenant_id: uuid.UUID,
    jti: uuid.UUID,
    family: uuid.UUID | None = None,
    remember: bool = False,
) -> tuple[str, datetime]:
    return create_token(
        token_type="refresh",
        user_id=user_id,
        membership_id=membership_id,
        tenant_id=tenant_id,
        jti=jti,
        ttl_seconds=settings.refresh_ttl,
        family=family,
    )


def decode_token(token: str, *, expected_type: str = "access") -> dict[str, Any]:
    try:
        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Token expired", code="token_expired") from exc
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedError("Invalid token", code="invalid_token") from exc
    if payload.get("typ") != expected_type:
        raise UnauthorizedError("Invalid token type", code="invalid_token_type")
    for claim in ("sub", "mbr", "tid", "jti"):
        if not payload.get(claim):
            raise UnauthorizedError("Invalid token payload", code="invalid_token")
    return payload
