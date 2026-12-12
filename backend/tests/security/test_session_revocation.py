"""Session revocation and membership disablement invalidate live tokens."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.security


def test_logout_revokes_access_and_refresh_tokens(
    client, tenant_a, login
):
    headers = tenant_a["headers"]
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200

    refreshed = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tenant_a["refresh_token"]}
    )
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

    refresh = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tenant_a["refresh_token"]}
    )
    assert refresh.status_code == 401
    assert refresh.json()["code"] == "session_revoked"

    relogin = login(tenant_a["email"])
    assert relogin["status"] == 200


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
