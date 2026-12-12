"""Identity repository: direct data access helpers."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.identity.models import TenantMembership, User, UserSession
from app.modules.tenancy.models import Tenant


def get_user_by_email(session: Session, email: str) -> User | None:
    return session.execute(
        select(User).where(User.email == email.strip().lower())
    ).scalar_one_or_none()


def get_user(session: Session, user_id: uuid.UUID) -> User | None:
    return session.get(User, user_id)


def create_user(
    session: Session, *, email: str, password_hash: str, full_name: str
) -> User:
    user = User(
        email=email.strip().lower(),
        password_hash=password_hash,
        full_name=full_name.strip(),
        is_active=True,
    )
    session.add(user)
    session.flush()
    return user


def get_membership(
    session: Session, *, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> TenantMembership | None:
    return session.execute(
        select(TenantMembership).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == user_id,
        )
    ).scalar_one_or_none()


def get_membership_by_id(
    session: Session, membership_id: uuid.UUID
) -> TenantMembership | None:
    return session.get(TenantMembership, membership_id)


def list_memberships_for_user(
    session: Session, user_id: uuid.UUID
) -> list[tuple[TenantMembership, Tenant]]:
    rows = session.execute(
        select(TenantMembership, Tenant)
        .join(Tenant, Tenant.id == TenantMembership.tenant_id)
        .where(TenantMembership.user_id == user_id)
        .order_by(Tenant.name)
    ).all()
    return [(row[0], row[1]) for row in rows]


def create_session(
    session: Session,
    *,
    jti: uuid.UUID,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    issued_at: datetime,
    expires_at: datetime,
    family_id: uuid.UUID | None = None,
    remember: bool = False,
) -> UserSession:
    row = UserSession(
        id=jti,
        user_id=user_id,
        tenant_id=tenant_id,
        issued_at=issued_at,
        expires_at=expires_at,
        family_id=family_id or jti,
        remember=remember,
    )
    session.add(row)
    session.flush()
    return row


def get_session_row(session: Session, jti: uuid.UUID) -> UserSession | None:
    return session.get(UserSession, jti)
