"""Identity service: registration, login, sessions, memberships."""

from __future__ import annotations

import logging
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import tenant_context
from app.core.config import settings
from app.core.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    ValidationError,
)
from app.core.rate_limit import (
    RateLimitDecision,
    account_digest,
    raise_if_limited,
    redis_login_limiter,
)
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    validate_password,
    verify_password,
)
from app.core.tenant_dependencies import bind_tenant_tx, bind_user_tx
from app.modules.audit.service import record_audit
from app.modules.identity import repository as repo
from app.modules.identity.models import TenantMembership, User, UserSession
from app.modules.identity.schemas import (
    InviteMemberRequest,
    LoginRequest,
    MembershipOut,
    MeResponse,
    RegisterRequest,
    TenantChoice,
    TokenResponse,
)
from app.modules.tenancy.models import MembershipRole, Role, Tenant
from app.modules.tenancy.service import (
    assign_role_to_membership,
    create_builtin_roles,
    get_roles_by_codes,
)

logger = logging.getLogger(__name__)
security_logger = logging.getLogger("app.security")

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _now() -> datetime:
    return datetime.now(UTC)


def _slugify(value: str) -> str:
    slug = _SLUG_RE.sub("-", value.strip().lower()).strip("-")
    return slug[:48] or "tenant"


def _issue_tokens(
    session: Session,
    *,
    user: User,
    membership: TenantMembership,
    tenant_id: uuid.UUID,
    existing_session: bool = False,
    jti: uuid.UUID | None = None,
    remember: bool = False,
    refresh_family: uuid.UUID | None = None,
) -> tuple[TokenResponse, str]:
    # A tenant switch reuses the current jti so the pre-switch access token
    # (bound to the old tenant) fails the session.tenant_id check immediately.
    session_jti = jti or uuid.uuid4()
    access_token, _ = create_access_token(
        user_id=user.id,
        membership_id=membership.id,
        tenant_id=tenant_id,
        jti=session_jti,
    )
    # Every refresh yields a NEW session row id (jti); the family stays stable so
    # a replayed token can be traced back to its chain.
    refresh_jti = uuid.uuid4()
    refresh_token, refresh_expires = create_refresh_token(
        user_id=user.id,
        membership_id=membership.id,
        tenant_id=tenant_id,
        jti=refresh_jti,
        family=refresh_family or refresh_jti,
    )
    if not existing_session:
        # Access tokens stay bound to the login session row (``jti``) so a
        # rotation does not invalidate live access tokens; the refresh chain
        # lives in its own rows linked by ``family_id``.
        repo.create_session(
            session,
            jti=session_jti,
            user_id=user.id,
            tenant_id=tenant_id,
            issued_at=_now(),
            expires_at=refresh_expires,
            family_id=refresh_family or session_jti,
            remember=remember,
        )
    if refresh_jti != session_jti:
        repo.create_session(
            session,
            jti=refresh_jti,
            user_id=user.id,
            tenant_id=tenant_id,
            issued_at=_now(),
            expires_at=refresh_expires,
            family_id=refresh_family or session_jti,
            remember=remember,
        )
    tokens = TokenResponse(
        access_token=access_token,
        expires_in=settings.jwt_ttl,
        user_id=user.id,
        tenant_id=tenant_id,
        membership_id=membership.id,
    )
    return tokens, refresh_token


def provision_tenant(
    session: Session, *, user_id: uuid.UUID, code: str, name: str
) -> tuple[Tenant, TenantMembership]:
    """Create a tenant, its builtin roles and the owner membership.

    The tenant id is generated first so RLS context can be bound before the
    tenant row insert (policy WITH CHECK uses app.tenant_id).
    """
    tenant_id = uuid.uuid4()
    bind_tenant_tx(session, tenant_id, user_id)
    tenant = Tenant(id=tenant_id, code=code, name=name, status="active")
    session.add(tenant)
    session.flush()
    roles = create_builtin_roles(session, tenant_id)
    membership = TenantMembership(
        tenant_id=tenant_id, user_id=user_id, status="active"
    )
    session.add(membership)
    session.flush()
    assign_role_to_membership(session, membership.id, roles["tenant_owner"].id)
    session.flush()
    tenant_context.set_context(
        tenant_context.TenantContext(
            tenant_id=tenant_id, user_id=user_id, membership_id=membership.id
        )
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="tenant.create",
        resource_type="tenant",
        resource_id=tenant_id,
        actor_user_id=user_id,
        actor_membership_id=membership.id,
        metadata={"code": code, "name": name},
    )
    return tenant, membership


def _map_integrity_error(exc: IntegrityError) -> ConflictError:
    constraint = ""
    diag = getattr(getattr(exc, "orig", None), "diag", None)
    if diag is not None:
        constraint = getattr(diag, "constraint_name", "") or ""
    if "users_email" in constraint:
        return ConflictError("Email is already registered", code="email_exists")
    if "tenants_code" in constraint:
        return ConflictError("Tenant code is already taken", code="tenant_code_exists")
    if "uq_roles_tenant_code" in constraint:
        return ConflictError("Role code already exists", code="role_code_exists")
    return ConflictError("Resource already exists")


def register(session: Session, data: RegisterRequest) -> RotationResult:
    validate_password(data.password)
    if repo.get_user_by_email(session, data.email) is not None:
        raise ConflictError("Email is already registered", code="email_exists")

    code = data.tenant_code or f"{_slugify(data.tenant_name)}-{uuid.uuid4().hex[:6]}"
    try:
        user = repo.create_user(
            session,
            email=data.email,
            password_hash=hash_password(data.password),
            full_name=data.full_name,
        )
        tenant, membership = provision_tenant(
            session, user_id=user.id, code=code, name=data.tenant_name
        )
        tokens, refresh_token = _issue_tokens(
            session,
            user=user,
            membership=membership,
            tenant_id=tenant.id,
            remember=data.remember,
        )
        record_audit(
            session,
            tenant_id=tenant.id,
            action="auth.register",
            resource_type="user",
            resource_id=user.id,
            actor_user_id=user.id,
            actor_membership_id=membership.id,
            metadata={"email": user.email},
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise _map_integrity_error(exc) from exc
    return RotationResult(tokens=tokens, refresh_token=refresh_token)


def _audit_failed_login(session: Session, user: User, email: str) -> None:
    try:
        bind_user_tx(session, user.id)
        rows = repo.list_memberships_for_user(session, user.id)
        active = [(m, t) for m, t in rows if m.status == "active" and t.status == "active"]
        if not active:
            return
        membership, tenant = active[0]
        bind_tenant_tx(session, tenant.id, user.id)
        record_audit(
            session,
            tenant_id=tenant.id,
            action="auth.login",
            resource_type="user",
            resource_id=user.id,
            actor_user_id=user.id,
            actor_membership_id=membership.id,
            result="failure",
            reason="invalid credentials",
            metadata={"email": email},
        )
        session.commit()
    except Exception:  # pragma: no cover - never mask the auth failure
        session.rollback()
        logger.exception("failed to write failed-login audit event")


def _audit_rate_limit(
    session: Session,
    *,
    action: str,
    account: str,
    source_ip: str | None,
    result: str,
    reason: str | None = None,
    metadata: dict[str, object] | None = None,
) -> None:
    """Record a throttle decision as a security log event.

    Login throttling happens *before* a tenant is known, so these events cannot
    be written to the tenant-scoped ``audit_events`` table without violating RLS
    (a tenant-less row is rejected by design). They are instead emitted to the
    structured security log with the same correlation fields, so the event is
    still queryable and traceable, and the raw account is never logged (only its
    digest). This must never raise or change the auth response.
    """
    payload: dict[str, object] = {
        "action": action,
        "result": result,
        "account_digest": account_digest(account),
        "source_ip": source_ip,
        "reason": reason,
    }
    if metadata:
        payload.update(metadata)
    try:
        security_logger.warning("security.%s", action, extra=payload)
    except Exception:  # pragma: no cover - logging must never mask auth
        pass


async def login(
    session: Session, data: LoginRequest, *, source_ip: str | None = None
) -> RotationResult:
    email = data.email.strip().lower()
    decision: RateLimitDecision = await redis_login_limiter.enforce(email, source_ip)
    if decision.degraded:
        _audit_rate_limit(
            session,
            action="auth.rate_limit_degraded",
            account=email,
            source_ip=source_ip,
            result="degraded" if decision.allowed else "failure",
            reason="redis_unavailable",
            metadata={"limited_dimension": decision.limited_dimension},
        )
    if not decision.allowed:
        _audit_rate_limit(
            session,
            action="auth.rate_limited",
            account=email,
            source_ip=source_ip,
            result="failure",
            reason=decision.limited_dimension,
        )
        raise_if_limited(decision)

    user = repo.get_user_by_email(session, email)
    if user is None or not verify_password(data.password, user.password_hash):
        await redis_login_limiter.record_failure(email, source_ip)
        if user is not None:
            _audit_failed_login(session, user, email)
        raise UnauthorizedError("Invalid email or password", code="invalid_credentials")
    if not user.is_active:
        raise UnauthorizedError("User is disabled", code="user_inactive")

    bind_user_tx(session, user.id)
    rows = repo.list_memberships_for_user(session, user.id)
    candidates = [
        (membership, tenant)
        for membership, tenant in rows
        if membership.status == "active"
        and tenant.status == "active"
        and tenant.deleted_at is None
        and (data.tenant_code is None or tenant.code == data.tenant_code)
    ]
    if not candidates:
        raise UnauthorizedError("No active tenant membership", code="no_tenant_membership")
    membership, tenant = candidates[0]

    bind_tenant_tx(session, tenant.id, user.id)
    tokens, refresh_token = _issue_tokens(
        session,
        user=user,
        membership=membership,
        tenant_id=tenant.id,
        remember=data.remember,
    )
    record_audit(
        session,
        tenant_id=tenant.id,
        action="auth.login",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=user.id,
        actor_membership_id=membership.id,
        metadata={"email": user.email},
    )
    session.commit()
    await redis_login_limiter.reset(email, source_ip)
    return RotationResult(tokens=tokens, refresh_token=refresh_token)


def _jti_from_refresh(refresh_token: str) -> uuid.UUID:
    payload = decode_token(refresh_token, expected_type="refresh")
    return uuid.UUID(payload["jti"])


def _revoke_family(
    session: Session,
    *,
    family: uuid.UUID,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    current: uuid.UUID | None = None,
) -> None:
    """Revoke every live token in the family, including the caller's own row.

    The caller's row is loaded in this transaction (before any bind change), so
    ``session.get`` returns it from the identity map even if it was loaded under
    a different RLS tenant context.
    """
    rows = list(
        session.scalars(
            select(UserSession).where(
                UserSession.family_id == family, UserSession.revoked_at.is_(None)
            )
        ).all()
    )
    if current is not None:
        own = session.get(UserSession, current)
        if own is not None and own.revoked_at is None and own not in rows:
            rows.append(own)
    now = _now()
    for row in rows:
        row.revoked_at = now
    if rows:
        record_audit(
            session,
            tenant_id=tenant_id,
            action="auth.refresh_reuse_detected",
            resource_type="session_family",
            resource_id=family,
            actor_user_id=user_id,
            result="failure",
            reason="refresh token reuse",
            metadata={"revoked_sessions": len(rows)},
        )


class RotationResult(NamedTuple):
    """Tokens plus the rotated refresh token (delivered via HttpOnly cookie)."""

    tokens: TokenResponse
    refresh_token: str


def _rotation_result(
    session: Session,
    *,
    user: User,
    membership: TenantMembership,
    tenant_id: uuid.UUID,
    remember: bool,
    source_ip: str | None,
    reuse_of: uuid.UUID | None = None,
    family: uuid.UUID | None = None,
) -> RotationResult:
    """Rotate within a family and revoke the consumed session row."""
    if reuse_of is not None:
        previous = repo.get_session_row(session, reuse_of)
        if previous is not None and previous.revoked_at is None:
            previous.revoked_at = _now()
    tokens, refresh_token = _issue_tokens(
        session,
        user=user,
        membership=membership,
        tenant_id=tenant_id,
        remember=remember,
        refresh_family=family,
    )
    new_jti = _jti_from_refresh(refresh_token)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="auth.refresh",
        resource_type="session",
        resource_id=new_jti,
        actor_user_id=user.id,
        actor_membership_id=membership.id,
        metadata={
            "rotated_from": str(reuse_of) if reuse_of else None,
            "remember": remember,
            "source_ip": source_ip,
        },
    )
    session.commit()
    return RotationResult(tokens=tokens, refresh_token=refresh_token)


def refresh(
    session: Session, refresh_token: str, *, source_ip: str | None = None
) -> RotationResult:
    """Rotate a refresh token and detect reuse of a revoked one.

    Reuse of an already-rotated/revoked refresh token means the token leaked, so
    the whole session family is revoked and the caller is rejected.
    """
    payload = decode_token(refresh_token, expected_type="refresh")
    user_id = uuid.UUID(payload["sub"])
    tenant_id = uuid.UUID(payload["tid"])
    jti = uuid.UUID(payload["jti"])
    family = uuid.UUID(payload.get("fam", str(jti)))
    bind_tenant_tx(session, tenant_id, user_id)

    row = repo.get_session_row(session, jti)
    if row is None:
        raise UnauthorizedError("Session not found", code="session_invalid")
    if row.revoked_at is not None:
        # Reuse of a consumed token: revoke the whole family, then reject.
        _revoke_family(
            session, family=family, user_id=user_id, tenant_id=tenant_id, current=jti
        )
        session.commit()
        raise UnauthorizedError("Refresh token already used", code="refresh_reuse")
    if row.expires_at <= _now():
        raise UnauthorizedError("Session expired", code="session_expired")
    user = repo.get_user(session, user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError("User is disabled", code="user_inactive")
    membership = repo.get_membership(session, tenant_id=tenant_id, user_id=user_id)
    if membership is None or membership.status != "active":
        raise ForbiddenError("Membership is not active", code="tenant_forbidden")

    return _rotation_result(
        session,
        user=user,
        membership=membership,
        tenant_id=tenant_id,
        remember=row.remember,
        source_ip=source_ip,
        reuse_of=jti,
        family=family,
    )


def logout(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    membership_id: uuid.UUID,
    jti: uuid.UUID,
) -> None:
    row = repo.get_session_row(session, jti)
    if row is not None:
        # Access token and refresh token chain share ``family_id``. Revoke the
        # whole family so neither the live access token nor the current refresh
        # cookie can be rotated after logout. The login row itself may have
        # family_id set to its own id, so the family always resolves to ``row``.
        family = row.family_id or row.id
        _revoke_family(session, family=family, user_id=user_id, tenant_id=tenant_id)
        record_audit(
            session,
            tenant_id=tenant_id,
            action="auth.logout",
            resource_type="session",
            resource_id=jti,
            actor_user_id=user_id,
            actor_membership_id=membership_id,
        )
    session.commit()


def switch_tenant(
    session: Session, *, user_id: uuid.UUID, current_jti: uuid.UUID, tenant_id: uuid.UUID
) -> RotationResult:
    """Re-issue tokens for another tenant the user genuinely belongs to.

    The client-supplied target tenant is never trusted on its own: membership is
    verified under the user-bound RLS bootstrap policy before any tenant bind.
    """
    user = repo.get_user(session, user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError("User is disabled", code="user_inactive")
    bind_user_tx(session, user_id)
    membership = repo.get_membership(session, tenant_id=tenant_id, user_id=user_id)
    if membership is None or membership.status != "active":
        raise ForbiddenError("Not a member of that tenant", code="tenant_forbidden")
    # The session row still belongs to the *current* tenant; load it while the
    # user bootstrap context is active, before rebinding to the target tenant.
    current = repo.get_session_row(session, current_jti)

    bind_tenant_tx(session, tenant_id, user_id)
    tenant = session.get(Tenant, tenant_id)
    if tenant is None or tenant.status != "active" or tenant.deleted_at is not None:
        raise ForbiddenError("Tenant is not active", code="tenant_forbidden")

    if current is None or current.revoked_at is not None:
        raise UnauthorizedError("Current session is not valid", code="session_invalid")

    # Rotate in place: reuse the same jti so the previous access token (which
    # carries the old tenant binding) stops resolving as soon as the row is
    # repointed at the new tenant/membership. The row was loaded under the user
    # bootstrap context, so use an explicit UPDATE rather than an ORM flush that
    # would re-read it under the new tenant policy.
    expires_at = _now() + timedelta(seconds=settings.refresh_ttl)
    session.execute(
        update(UserSession)
        .where(UserSession.id == current_jti)
        .values(tenant_id=tenant_id, expires_at=expires_at)
    )
    session.flush()

    record_audit(
        session,
        tenant_id=tenant_id,
        action="auth.switch_tenant",
        resource_type="tenant",
        resource_id=tenant_id,
        actor_user_id=user_id,
        actor_membership_id=membership.id,
        metadata={"jti": str(current_jti)},
    )
    tokens, refresh_token = _issue_tokens(
        session,
        user=user,
        membership=membership,
        tenant_id=tenant_id,
        existing_session=True,
        jti=current_jti,
        remember=current.remember,
    )
    session.commit()
    return RotationResult(tokens=tokens, refresh_token=refresh_token)


def list_tenant_choices(session: Session, *, user_id: uuid.UUID) -> list[TenantChoice]:
    bind_user_tx(session, user_id)
    rows = repo.list_memberships_for_user(session, user_id)
    return [
        TenantChoice(
            tenant_id=tenant.id,
            tenant_code=tenant.code,
            tenant_name=tenant.name,
            membership_id=membership.id,
            status=membership.status,
        )
        for membership, tenant in rows
        if tenant.deleted_at is None and tenant.status == "active"
    ]


def me(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    membership_id: uuid.UUID,
    permissions: frozenset[str],
    roles: tuple[str, ...],
) -> MeResponse:
    user = repo.get_user(session, user_id)
    tenant = session.get(Tenant, tenant_id)
    if user is None or tenant is None:
        raise UnauthorizedError("Principal no longer valid")
    return MeResponse(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        tenant_id=tenant.id,
        tenant_code=tenant.code,
        tenant_name=tenant.name,
        membership_id=membership_id,
        roles=list(roles),
        permissions=sorted(permissions),
    )


def _roles_by_membership(
    session: Session, membership_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[str]]:
    if not membership_ids:
        return {}
    rows = session.execute(
        select(MembershipRole.membership_id, Role.code)
        .join(Role, Role.id == MembershipRole.role_id)
        .where(MembershipRole.membership_id.in_(membership_ids))
    ).all()
    result: dict[uuid.UUID, list[str]] = {}
    for membership_id, code in rows:
        result.setdefault(membership_id, []).append(code)
    return {key: sorted(value) for key, value in result.items()}


def _membership_out(session: Session, membership: TenantMembership) -> MembershipOut:
    user = session.get(User, membership.user_id)
    roles = _roles_by_membership(session, [membership.id]).get(membership.id, [])
    return MembershipOut(
        id=membership.id,
        user_id=membership.user_id,
        email=user.email if user else "",
        full_name=user.full_name if user else "",
        status=membership.status,
        roles=roles,
        created_at=membership.created_at,
    )


def list_memberships(session: Session, tenant_id: uuid.UUID) -> list[MembershipOut]:
    memberships = list(
        session.execute(
            select(TenantMembership)
            .where(TenantMembership.tenant_id == tenant_id)
            .order_by(TenantMembership.created_at)
        ).scalars()
    )
    roles = _roles_by_membership(session, [m.id for m in memberships])
    users = {
        user.id: user
        for user in session.execute(
            select(User).where(User.id.in_([m.user_id for m in memberships] or [uuid.uuid4()]))
        ).scalars()
    }
    return [
        MembershipOut(
            id=m.id,
            user_id=m.user_id,
            email=users[m.user_id].email if m.user_id in users else "",
            full_name=users[m.user_id].full_name if m.user_id in users else "",
            status=m.status,
            roles=roles.get(m.id, []),
            created_at=m.created_at,
        )
        for m in memberships
    ]


def invite_member(
    session: Session,
    tenant_id: uuid.UUID,
    data: InviteMemberRequest,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> MembershipOut:
    if not data.role_codes:
        raise ValidationError("At least one role is required")
    roles = get_roles_by_codes(session, tenant_id, data.role_codes, scope="tenant")

    user = repo.get_user_by_email(session, data.email)
    if user is None:
        # Invited users get an unusable random password until they set one.
        password = f"{secrets.token_urlsafe(24)}a1"
        user = repo.create_user(
            session,
            email=data.email,
            password_hash=hash_password(password),
            full_name=data.full_name or data.email.split("@")[0],
        )
    membership = repo.get_membership(session, tenant_id=tenant_id, user_id=user.id)
    if membership is not None:
        raise ConflictError("User is already a member of this tenant", code="member_exists")
    membership = TenantMembership(tenant_id=tenant_id, user_id=user.id, status="active")
    session.add(membership)
    session.flush()
    for role in roles:
        assign_role_to_membership(session, membership.id, role.id)
    session.flush()
    record_audit(
        session,
        tenant_id=tenant_id,
        action="tenant.member.invite",
        resource_type="membership",
        resource_id=membership.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"email": user.email, "roles": sorted(data.role_codes)},
    )
    out = _membership_out(session, membership)
    session.commit()
    return out


def update_membership(
    session: Session,
    tenant_id: uuid.UUID,
    membership_id: uuid.UUID,
    *,
    status: str | None,
    role_codes: list[str] | None,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> MembershipOut:
    membership = session.get(TenantMembership, membership_id)
    if membership is None or membership.tenant_id != tenant_id:
        raise NotFoundError("Membership not found")
    before: dict[str, object] = {"status": membership.status}
    if status is not None:
        membership.status = status
    if role_codes is not None:
        if not role_codes:
            raise ValidationError("At least one role is required")
        roles = get_roles_by_codes(session, tenant_id, role_codes, scope="tenant")
        session.execute(
            delete(MembershipRole).where(MembershipRole.membership_id == membership.id)
        )
        for role in roles:
            assign_role_to_membership(session, membership.id, role.id)
        before["roles"] = sorted(role_codes)
    session.flush()
    record_audit(
        session,
        tenant_id=tenant_id,
        action="tenant.member.update",
        resource_type="membership",
        resource_id=membership.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "before": before,
            "after": {"status": membership.status, "roles": role_codes},
        },
    )
    out = _membership_out(session, membership)
    session.commit()
    return out
