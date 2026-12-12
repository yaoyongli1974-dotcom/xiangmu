"""Identity service: registration, login, sessions, memberships."""

from __future__ import annotations

import logging
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta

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
from app.core.rate_limit import login_throttle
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
) -> TokenResponse:
    # A tenant switch reuses the current jti so the pre-switch access token
    # (bound to the old tenant) fails the session.tenant_id check immediately.
    session_jti = jti or uuid.uuid4()
    access_token, _ = create_access_token(
        user_id=user.id,
        membership_id=membership.id,
        tenant_id=tenant_id,
        jti=session_jti,
    )
    refresh_token, refresh_expires = create_refresh_token(
        user_id=user.id,
        membership_id=membership.id,
        tenant_id=tenant_id,
        jti=session_jti,
    )
    if not existing_session:
        repo.create_session(
            session,
            jti=session_jti,
            user_id=user.id,
            tenant_id=tenant_id,
            issued_at=_now(),
            expires_at=refresh_expires,
        )
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.jwt_ttl,
        user_id=user.id,
        tenant_id=tenant_id,
        membership_id=membership.id,
    )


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


def register(session: Session, data: RegisterRequest) -> TokenResponse:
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
        tokens = _issue_tokens(
            session, user=user, membership=membership, tenant_id=tenant.id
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
    return tokens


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


def login(
    session: Session, data: LoginRequest, *, source_ip: str | None = None
) -> TokenResponse:
    email = data.email.strip().lower()
    login_throttle.check(email, source_ip)
    user = repo.get_user_by_email(session, email)
    if user is None or not verify_password(data.password, user.password_hash):
        login_throttle.record_failure(email, source_ip)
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
    tokens = _issue_tokens(session, user=user, membership=membership, tenant_id=tenant.id)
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
    login_throttle.reset(email, source_ip)
    return tokens


def refresh(session: Session, refresh_token: str) -> TokenResponse:
    payload = decode_token(refresh_token, expected_type="refresh")
    user_id = uuid.UUID(payload["sub"])
    tenant_id = uuid.UUID(payload["tid"])
    jti = uuid.UUID(payload["jti"])
    bind_tenant_tx(session, tenant_id, user_id)

    row = repo.get_session_row(session, jti)
    if row is None or row.revoked_at is not None:
        raise UnauthorizedError("Session revoked", code="session_revoked")
    if row.expires_at <= _now():
        raise UnauthorizedError("Session expired", code="session_expired")
    user = repo.get_user(session, user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError("User is disabled", code="user_inactive")
    membership = repo.get_membership(session, tenant_id=tenant_id, user_id=user_id)
    if membership is None or membership.status != "active":
        raise ForbiddenError("Membership is not active", code="tenant_forbidden")

    access_token, _ = create_access_token(
        user_id=user_id, membership_id=membership.id, tenant_id=tenant_id, jti=jti
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="auth.refresh",
        resource_type="session",
        resource_id=jti,
        actor_user_id=user_id,
        actor_membership_id=membership.id,
    )
    session.commit()
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.jwt_ttl,
        user_id=user_id,
        tenant_id=tenant_id,
        membership_id=membership.id,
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
    if row is not None and row.revoked_at is None:
        row.revoked_at = _now()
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
) -> TokenResponse:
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
    tokens = _issue_tokens(
        session,
        user=user,
        membership=membership,
        tenant_id=tenant_id,
        existing_session=True,
        jti=current_jti,
    )
    session.commit()
    return tokens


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
