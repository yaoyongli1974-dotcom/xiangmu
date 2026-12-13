"""Session revocation and membership disablement invalidate live tokens."""

from __future__ import annotations

import pytest

from app.modules.identity.cookies import REFRESH_COOKIE

pytestmark = pytest.mark.security


def test_logout_revokes_access_and_refresh_tokens(client, tenant_a, refresh_token, login):
    headers = tenant_a["headers"]
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    issued = refresh_token()
    assert issued

    refreshed = client.post("/api/v1/auth/refresh")
    assert refreshed.status_code == 200
    new_access = refreshed.json()["access_token"]
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {new_access}"}
        ).status_code
        == 200
    )

    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 401
    assert me.json()["code"] == "session_revoked"

    # The session row is revoked by logout. Presenting a refresh token from that
    # chain is indistinguishable from replaying a consumed credential, so the
    # family-reuse guard fires: still a hard 401, never a silent success.
    client.cookies.set(REFRESH_COOKIE, issued, path="/api/v1/auth")
    refresh = client.post("/api/v1/auth/refresh")
    assert refresh.status_code == 401
    assert refresh.json()["code"] in {"session_revoked", "refresh_reuse"}

    relogin = login(tenant_a["email"])
    assert relogin["status"] == 200


def test_logout_revokes_current_refresh_cookie(client, tenant_a, refresh_token):
    """A cookie captured just before logout must not rotate afterwards.

    Regression guard: logout previously revoked only the access-token session
    row, leaving the live refresh row in the family, so a stolen pre-logout
    cookie still produced fresh tokens.
    """
    headers = tenant_a["headers"]
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    current = refresh_token()
    assert current

    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204

    client.cookies.set(REFRESH_COOKIE, current, path="/api/v1/auth")
    replay = client.post("/api/v1/auth/refresh")
    assert replay.status_code == 401
    assert replay.json()["code"] in {"session_revoked", "refresh_reuse"}


def test_refresh_rotation_invalidates_previous_token(client, tenant_a, refresh_token):
    original = refresh_token()
    assert original

    first = client.post("/api/v1/auth/refresh")
    assert first.status_code == 200
    rotated = refresh_token()
    assert rotated and rotated != original

    # Replaying the consumed token must fail and blow up the session family.
    client.cookies.set(REFRESH_COOKIE, original, path="/api/v1/auth")
    replay = client.post("/api/v1/auth/refresh")
    assert replay.status_code == 401
    assert replay.json()["code"] == "refresh_reuse"

    # The legitimately rotated token is now revoked too (family-wide revoke).
    client.cookies.set(REFRESH_COOKIE, rotated, path="/api/v1/auth")
    after = client.post("/api/v1/auth/refresh")
    assert after.status_code == 401
    assert after.json()["code"] in {"session_revoked", "refresh_reuse"}

    # Documented limitation: rotation retires the refresh chain only; access
    # tokens already issued stay valid until their short TTL (<=15 min) or logout.
    me = client.get("/api/v1/auth/me", headers=tenant_a["headers"])
    assert me.status_code == 200


def test_refresh_requires_cookie_or_body(client):
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_disabled_membership_invalidates_live_token(client, tenant_a):
    response = client.patch(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships/{tenant_a['membership_id']}",
        headers=tenant_a["headers"],
        json={"status": "disabled"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "disabled"

    me = client.get("/api/v1/auth/me", headers=tenant_a["headers"])
    assert me.status_code == 403
    assert me.json()["code"] == "tenant_forbidden"


def test_garbage_token_is_rejected(client):
    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == "invalid_token"
