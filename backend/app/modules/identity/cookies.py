"""Refresh-token cookie helpers.

The refresh token is only ever delivered as an HttpOnly cookie so that browser
JavaScript (and therefore XSS payloads) cannot read it. The access token stays
in memory on the client.
"""

from __future__ import annotations

from fastapi import Response

from app.core.config import settings

REFRESH_COOKIE = "xiangmu_refresh"


def _secure() -> bool:
    return settings.cookie_secure and settings.env not in {"local", "test", "dev"}


def set_refresh_cookie(response: Response, token: str, *, remember: bool) -> None:
    max_age = settings.refresh_ttl if remember else settings.session_cookie_ttl
    response.set_cookie(
        key=REFRESH_COOKIE,
        value=token,
        max_age=max_age,
        httponly=True,
        secure=_secure(),
        samesite="strict",
        path="/api/v1/auth",
        domain=settings.cookie_domain,
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE,
        path="/api/v1/auth",
        httponly=True,
        secure=_secure(),
        samesite="strict",
        domain=settings.cookie_domain,
    )
