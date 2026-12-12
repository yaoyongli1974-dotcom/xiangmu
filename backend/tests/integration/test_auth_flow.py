"""Integration: registration, login throttling, refresh, logout, memberships."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration


def test_register_login_me_refresh_logout(client, tenant_a, refresh_token):
    me = client.get("/api/v1/auth/me", headers=tenant_a["headers"])
    assert me.status_code == 200
    body = me.json()
    assert body["email"] == "alice@example.com"
    assert body["tenant_id"] == tenant_a["tenant_id"]
    assert "tenant_owner" in body["roles"]
    assert "project.create" in body["permissions"]

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "Passw0rd123"},
    )
    assert login.status_code == 200
    assert login.json()["tenant_id"] == tenant_a["tenant_id"]

    first_refresh = refresh_token()
    assert first_refresh
    refreshed = client.post("/api/v1/auth/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["expires_in"] > 0
    assert "refresh_token" not in refreshed.json()
    assert refresh_token() and refresh_token() != first_refresh

    logout = client.post("/api/v1/auth/logout", headers=tenant_a["headers"])
    assert logout.status_code == 204


def test_duplicate_email_and_tenant_code_conflict(client, tenant_a):
    duplicate = client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@example.com",
            "password": "Passw0rd123",
            "full_name": "Alice Again",
            "tenant_name": "Other",
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "email_exists"

    same_code = client.post(
        "/api/v1/auth/register",
        json={
            "email": "other@example.com",
            "password": "Passw0rd123",
            "full_name": "Other User",
            "tenant_name": "Other",
            "tenant_code": "alpha",
        },
    )
    assert same_code.status_code == 409
    assert same_code.json()["code"] == "tenant_code_exists"


def test_weak_password_rejected(client):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "weak@example.com",
            "password": "allletters",
            "full_name": "Weak",
            "tenant_name": "Weak Co",
        },
    )
    assert response.status_code == 422


def test_failed_login_is_audited(client, tenant_a):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "WrongPass123"},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "invalid_credentials"

    audit = client.get(
        "/api/v1/audit", headers=tenant_a["headers"], params={"action": "auth.login"}
    )
    assert audit.status_code == 200
    results = [item["result"] for item in audit.json()["items"]]
    assert "failure" in results


def test_login_lockout_after_repeated_failures(client, tenant_a):
    from app.core import redis as redis_module

    for _ in range(3):
        response = client.post(
            "/api/v1/auth/login",
            json={"email": "alice@example.com", "password": "WrongPass123"},
        )
        assert response.status_code == 401

    locked = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "Passw0rd123"},
    )
    assert locked.status_code == 429
    assert locked.json()["code"] == "rate_limited"
    assert int(locked.headers["Retry-After"]) > 0

    # Clear the Redis windows (expiry is time-based, not process-local). Use a
    # throwaway *sync* client so this works from a sync test.
    import redis as sync_redis

    sync_client = sync_redis.Redis.from_url(redis_module.settings.redis_url)
    sync_client.flushdb()
    sync_client.close()
    recovered = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "Passw0rd123"},
    )
    assert recovered.status_code == 200


def test_membership_invite_and_role_update(client, tenant_a):
    invite = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": "newbie@example.com", "role_codes": ["member"]},
    )
    assert invite.status_code == 201, invite.text
    membership = invite.json()
    assert membership["email"] == "newbie@example.com"
    assert membership["roles"] == ["member"]

    duplicate = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": "newbie@example.com"},
    )
    assert duplicate.status_code == 409

    bad_role = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": "badrole@example.com", "role_codes": ["nope"]},
    )
    assert bad_role.status_code == 422

    updated = client.patch(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships/{membership['id']}",
        headers=tenant_a["headers"],
        json={"role_codes": ["tenant_admin"]},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["roles"] == ["tenant_admin"]

    listed = client.get(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
    )
    assert listed.status_code == 200
    emails = {item["email"] for item in listed.json()}
    assert emails == {"alice@example.com", "newbie@example.com"}


def test_login_tenant_selection(client, tenant_a, tenant_b):
    invite = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": tenant_b["email"], "role_codes": ["member"]},
    )
    assert invite.status_code == 201, invite.text

    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": tenant_b["email"],
            "password": "Passw0rd123",
            "tenant_code": "alpha",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["tenant_id"] == tenant_a["tenant_id"]

    wrong_tenant = client.post(
        "/api/v1/auth/login",
        json={
            "email": tenant_b["email"],
            "password": "Passw0rd123",
            "tenant_code": "does-not-exist",
        },
    )
    assert wrong_tenant.status_code == 401
