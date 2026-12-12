"""Shared test helpers (imported as ``from helpers import ...``)."""

from __future__ import annotations

import os

from sqlalchemy import text

RUNTIME_TEST_URL = os.environ["DATABASE_URL"]


def set_tenant_context(connection, tenant_id, user_id=None) -> None:
    connection.execute(
        text("SELECT set_config('app.tenant_id', :value, true)"),
        {"value": str(tenant_id)},
    )
    if user_id is not None:
        connection.execute(
            text("SELECT set_config('app.user_id', :value, true)"),
            {"value": str(user_id)},
        )


def create_project(client, headers, code="P-001", name="Project") -> dict:
    response = client.post(
        "/api/v1/projects", json={"code": code, "name": name}, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_org(client, headers, code="HQ", name="Headquarters", parent_id=None) -> dict:
    payload = {"code": code, "name": name}
    if parent_id:
        payload["parent_id"] = parent_id
    response = client.post("/api/v1/organizations", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()
