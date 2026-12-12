"""Identity/auth HTTP endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.errors import UnauthorizedError
from app.core.tenant_dependencies import (
    CurrentPrincipal,
    TenantAccess,
    path_tenant_access,
)
from app.modules.identity import service
from app.modules.identity.cookies import REFRESH_COOKIE, clear_refresh_cookie, set_refresh_cookie
from app.modules.identity.schemas import (
    InviteMemberRequest,
    LoginRequest,
    MembershipOut,
    MeResponse,
    RefreshRequest,
    RegisterRequest,
    SwitchTenantRequest,
    TenantChoice,
    TokenResponse,
    UpdateMembershipRequest,
)

auth_router = APIRouter(prefix="/auth", tags=["auth"])
membership_router = APIRouter(prefix="/tenants/{tenant_id}/memberships", tags=["memberships"])


@auth_router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    response: Response,
    session: Session = Depends(get_session),
) -> TokenResponse:
    result = service.register(session, payload)
    set_refresh_cookie(response, result.refresh_token, remember=payload.remember)
    return result.tokens


@auth_router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
) -> TokenResponse:
    from app.core.rate_limit import client_ip_from_request

    source_ip = client_ip_from_request(
        request.client.host if request.client else None,
        request.headers.get("x-forwarded-for"),
    )
    result = await service.login(session, payload, source_ip=source_ip)
    set_refresh_cookie(response, result.refresh_token, remember=payload.remember)
    return result.tokens


@auth_router.post("/refresh", response_model=TokenResponse)
def refresh(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    session: Session = Depends(get_session),
) -> TokenResponse:
    token = request.cookies.get(REFRESH_COOKIE)
    if token is None and payload is not None:
        token = payload.refresh_token
    if token is None:
        raise UnauthorizedError("Missing refresh token", code="refresh_required")
    source_ip = request.client.host if request.client else None
    result = service.refresh(session, token, source_ip=source_ip)
    # Rotation: the previous token is now revoked, hand out the new one.
    set_refresh_cookie(response, result.refresh_token, remember=False)
    return result.tokens


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    principal: CurrentPrincipal,
    response: Response,
    session: Session = Depends(get_session),
) -> None:
    clear_refresh_cookie(response)
    service.logout(
        session,
        user_id=principal.user_id,
        tenant_id=principal.tenant_id,
        membership_id=principal.membership_id,
        jti=principal.jti,
    )


@auth_router.get("/me", response_model=MeResponse)
def me(principal: CurrentPrincipal, session: Session = Depends(get_session)) -> MeResponse:
    return service.me(
        session,
        user_id=principal.user_id,
        tenant_id=principal.tenant_id,
        membership_id=principal.membership_id,
        permissions=principal.permissions,
        roles=principal.roles,
    )


@auth_router.get("/memberships", response_model=list[TenantChoice])
def memberships(
    principal: CurrentPrincipal, session: Session = Depends(get_session)
) -> list[TenantChoice]:
    return service.list_tenant_choices(session, user_id=principal.user_id)


@auth_router.post("/switch-tenant", response_model=TokenResponse)
def switch_tenant(
    payload: SwitchTenantRequest,
    principal: CurrentPrincipal,
    response: Response,
    session: Session = Depends(get_session),
) -> TokenResponse:
    result = service.switch_tenant(
        session,
        user_id=principal.user_id,
        current_jti=principal.jti,
        tenant_id=payload.tenant_id,
    )
    set_refresh_cookie(response, result.refresh_token, remember=False)
    return result.tokens


@membership_router.get("", response_model=list[MembershipOut])
def list_memberships(
    access: TenantAccess = Depends(path_tenant_access("tenant.member.read")),
) -> list[MembershipOut]:
    return service.list_memberships(access.session, access.principal.tenant_id)


@membership_router.post("", response_model=MembershipOut, status_code=status.HTTP_201_CREATED)
def invite_member(
    payload: InviteMemberRequest,
    access: TenantAccess = Depends(path_tenant_access("tenant.member.invite")),
) -> MembershipOut:
    return service.invite_member(
        access.session,
        access.principal.tenant_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@membership_router.patch("/{membership_id}", response_model=MembershipOut)
def update_membership(
    membership_id: uuid.UUID,
    payload: UpdateMembershipRequest,
    access: TenantAccess = Depends(path_tenant_access("tenant.member.update")),
) -> MembershipOut:
    return service.update_membership(
        access.session,
        access.principal.tenant_id,
        membership_id,
        status=payload.status,
        role_codes=payload.role_codes,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
