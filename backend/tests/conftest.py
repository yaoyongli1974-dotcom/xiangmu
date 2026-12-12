"""Test fixtures: real PostgreSQL, app_runtime role, fresh migrated schema.

The suite owns a dedicated ``xiangmu_test`` database. It is dropped/recreated at
session start (no other database is touched) and truncated between tests.
"""

from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]

PG_HOST = os.environ.get("TEST_PG_HOST", "localhost")
PG_PORT = os.environ.get("TEST_PG_PORT", "55432")
PG_ADMIN = os.environ.get("TEST_PG_ADMIN", "postgres")
PG_ADMIN_PASSWORD = os.environ.get("TEST_PG_ADMIN_PASSWORD", "xmdevpw")
PG_APP = "app_runtime"
PG_APP_PASSWORD = os.environ.get("TEST_PG_APP_PASSWORD", "app_runtime_pw")
TEST_DB = os.environ.get("TEST_DB_NAME", "xiangmu_test")

ADMIN_MAINT_URL = f"postgresql+psycopg://{PG_ADMIN}:{PG_ADMIN_PASSWORD}@{PG_HOST}:{PG_PORT}/postgres"
ADMIN_TEST_URL = f"postgresql+psycopg://{PG_ADMIN}:{PG_ADMIN_PASSWORD}@{PG_HOST}:{PG_PORT}/{TEST_DB}"
RUNTIME_TEST_URL = (
    f"postgresql+psycopg://{PG_APP}:{PG_APP_PASSWORD}@{PG_HOST}:{PG_PORT}/{TEST_DB}"
)

STORAGE_DIR = Path(tempfile.gettempdir()) / "opencode" / "xiangmu-test-storage"

# Must be set before importing the application (settings are cached at import).
os.environ["ENV"] = "test"
os.environ["DATABASE_URL"] = RUNTIME_TEST_URL
os.environ["MIGRATION_DATABASE_URL"] = ADMIN_TEST_URL
os.environ["BCRYPT_ROUNDS"] = "4"
os.environ["LOGIN_LIMIT"] = "3"
os.environ["LOGIN_WINDOW_SECONDS"] = "300"
os.environ["LOGIN_LOCKOUT_SECONDS"] = "300"
os.environ["STORAGE_DIR"] = str(STORAGE_DIR)
os.environ["SEED_DEMO"] = "0"
os.environ["CORS_ORIGINS"] = ""

import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from alembic import command  # noqa: E402
from app.core.rate_limit import login_throttle  # noqa: E402
from app.main import app  # noqa: E402
from app.modules.identity.cookies import REFRESH_COOKIE  # noqa: E402

TRUNCATE_SQL = """
TRUNCATE TABLE
    audit_events,
    sessions,
    file_objects,
    membership_roles,
    role_permissions,
    roles,
    project_memberships,
    projects,
    organizations,
    tenant_memberships,
    users,
    tenants
RESTART IDENTITY CASCADE
"""


def make_alembic_config(url: str) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", url)
    return config


@pytest.fixture(scope="session", autouse=True)
def database() -> None:
    admin = create_engine(ADMIN_MAINT_URL, isolation_level="AUTOCOMMIT", future=True)
    with admin.connect() as connection:
        connection.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :name AND pid <> pg_backend_pid()"
            ),
            {"name": TEST_DB},
        )
        connection.execute(text(f'DROP DATABASE IF EXISTS "{TEST_DB}"'))
        connection.execute(text(f'CREATE DATABASE "{TEST_DB}"'))
    command.upgrade(make_alembic_config(ADMIN_TEST_URL), "head")
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    yield
    admin.dispose()


@pytest.fixture(scope="session")
def admin_engine():
    engine = create_engine(ADMIN_TEST_URL, future=True)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def admin_session_factory(admin_engine):
    return sessionmaker(bind=admin_engine, expire_on_commit=False)


@pytest.fixture(scope="session")
def runtime_engine():
    engine = create_engine(RUNTIME_TEST_URL, pool_size=3, max_overflow=0, future=True)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_state(database, admin_engine):
    from app.modules.documents.storage import get_storage

    with admin_engine.begin() as connection:
        connection.execute(text(TRUNCATE_SQL))
    login_throttle.clear()
    storage = get_storage()
    storage.clear()
    yield
    login_throttle.clear()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def client_no_raise():
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def register_user(client):
    def _register(
        email: str | None = None,
        tenant_name: str = "Tenant A",
        tenant_code: str | None = None,
    ) -> dict:
        email = email or f"user-{uuid.uuid4().hex[:10]}@example.com"
        payload = {
            "email": email,
            "password": "Passw0rd123",
            "full_name": "Test User",
            "tenant_name": tenant_name,
        }
        if tenant_code:
            payload["tenant_code"] = tenant_code
        response = client.post("/api/v1/auth/register", json=payload)
        assert response.status_code == 201, response.text
        data = response.json()
        data["email"] = email
        data["headers"] = {"Authorization": f"Bearer {data['access_token']}"}
        return data

    return _register


@pytest.fixture
def refresh_token(client):
    """Read the HttpOnly refresh cookie the test client holds."""

    def _token() -> str | None:
        return client.cookies.get(REFRESH_COOKIE)

    return _token


@pytest.fixture
def tenant_a(register_user):
    return register_user(email="alice@example.com", tenant_name="Alpha", tenant_code="alpha")


@pytest.fixture
def tenant_b(register_user):
    return register_user(email="bob@example.com", tenant_name="Beta", tenant_code="beta")


@pytest.fixture
def login(client):
    def _login(email: str, password: str = "Passw0rd123", tenant_code: str | None = None) -> dict:
        payload = {"email": email, "password": password}
        if tenant_code:
            payload["tenant_code"] = tenant_code
        response = client.post("/api/v1/auth/login", json=payload)
        return {
            "status": response.status_code,
            "json": response.json() if response.content else {},
            "headers": (
                {"Authorization": f"Bearer {response.json()['access_token']}"}
                if response.status_code == 200
                else {}
            ),
        }

    return _login
