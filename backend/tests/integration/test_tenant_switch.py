"""Integration: multi-tenant membership discovery and genuine tenant switching.

These tests use the real API plus real PostgreSQL. Tenant switching must never be
possible for a tenant the caller is not an active member of, and the previous
session must be revoked when a switch succeeds.
"""

from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.integration


def _make_user_in_two_tenants(client, tenant_a, tenant_b, admin_session_factory):
    """Create a user who is an active member of both tenant A and tenant B."""
    email = f"multi-{uuid.uuid4().hex[:8]}@example.com"
    created = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Passw0rd123",
            "full_name": "Multi Tenant",
            "tenant_name": "Solo",
        },
    )
    assert created.status_code == 201, created.text
    solo = created.json()
    solo_headers = {"Authorization": f"Bearer {solo['access_token']}"}

    # Owner of tenant A invites the user into A; then user joins B as well.
    invite = client.post(
        "/api/v1/tenants/"
        f"{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": email, "role_codes": ["member"]},
    )
    assert invite.status_code in (200, 201), invite.text

    join_b = client.post(
        "/api/v1/tenants/"
        f"{tenant_b['tenant_id']}/memberships",
        headers=tenant_b["headers"],
        json={"email": email, "role_codes": ["member"]},
    )
    assert join_b.status_code in (200, 201), join_b.text

    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    tokens = login.json()
    return email, tokens, {"Authorization": f"Bearer {tokens['access_token']}"}, solo_headers


def test_memberships_lists_all_joinable_tenants(client, tenant_a, tenant_b, admin_session_factory):
    _email, tokens, headers, _solo = _make_user_in_two_tenants(
        client, tenant_a, tenant_b, admin_session_factory
    )

    response = client.get("/api/v1/auth/memberships", headers=headers)
    assert response.status_code == 200, response.text
    codes = {row["tenant_code"] for row in response.json()}
    assert {"alpha", "beta"} <= codes
    # The current tenant resolution must be consistent with the token.
    assert tokens["tenant_id"] in {row["tenant_id"] for row in response.json()}


def test_switch_tenant_issues_tokens_for_target_tenant(
    client, tenant_a, tenant_b, admin_session_factory
):
    _email, _tokens, headers, _solo = _make_user_in_two_tenants(
        client, tenant_a, tenant_b, admin_session_factory
    )

    switched = client.post(
        "/api/v1/auth/switch-tenant",
        headers=headers,
        json={"tenant_id": tenant_b["tenant_id"]},
    )
    assert switched.status_code == 200, switched.text
    body = switched.json()
    assert body["tenant_id"] == tenant_b["tenant_id"]
    assert body["access_token"] != headers["Authorization"].split(" ", 1)[1]

    new_headers = {"Authorization": f"Bearer {body['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=new_headers)
    assert me.status_code == 200, me.text
    assert me.json()["tenant_id"] == tenant_b["tenant_id"]

    # The token used before the switch must no longer authenticate.
    old = client.get("/api/v1/auth/me", headers=headers)
    assert old.status_code == 401


def test_switch_to_foreign_tenant_is_forbidden(client, tenant_a, tenant_b, admin_session_factory):
    _email, _tokens, headers, _solo = _make_user_in_two_tenants(
        client, tenant_a, tenant_b, admin_session_factory
    )

    # A fresh unrelated tenant the caller is not a member of.
    outsider = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"outsider-{uuid.uuid4().hex[:8]}@example.com",
            "password": "Passw0rd123",
            "full_name": "Outsider",
            "tenant_name": "Gamma",
            "tenant_code": "gamma",
        },
    )
    assert outsider.status_code == 201, outsider.text
    foreign_tenant_id = outsider.json()["tenant_id"]

    response = client.post(
        "/api/v1/auth/switch-tenant",
        headers=headers,
        json={"tenant_id": foreign_tenant_id},
    )
    assert response.status_code == 403, response.text
    assert response.json()["code"] == "tenant_forbidden"

    # Still bound to the original tenant after a rejected switch.
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["tenant_id"] != foreign_tenant_id


def test_switch_to_suspended_membership_is_forbidden(
    client, tenant_a, tenant_b, admin_session_factory
):
    email, _tokens, headers, _solo = _make_user_in_two_tenants(
        client, tenant_a, tenant_b, admin_session_factory
    )

    listing = client.get(
        f"/api/v1/tenants/{tenant_b['tenant_id']}/memberships", headers=tenant_b["headers"]
    ).json()
    target = next(row for row in listing if row["email"] == email)
    suspended = client.patch(
        f"/api/v1/tenants/{tenant_b['tenant_id']}/memberships/{target['id']}",
        headers=tenant_b["headers"],
        json={"status": "disabled"},
    )
    assert suspended.status_code == 200, suspended.text

    response = client.post(
        "/api/v1/auth/switch-tenant",
        headers=headers,
        json={"tenant_id": tenant_b["tenant_id"]},
    )
    assert response.status_code == 403, response.text


def test_version_endpoint(client):
    response = client.get("/api/v1/version")
    assert response.status_code == 200
    assert response.json()["version"] == "0.11.0"
