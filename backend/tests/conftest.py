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
# Real Redis is used when reachable; otherwise tests opt into fakeredis.
os.environ.setdefault("REDIS_URL", os.environ.get("TEST_REDIS_URL", "redis://localhost:56379/15"))
os.environ["RATE_LIMIT_DEGRADED_GRACE_SECONDS"] = "2"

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


def _db_is_reachable() -> bool:
    """Cheap probe so pure unit tests can run without PostgreSQL/Redis."""

    try:
        engine = create_engine(ADMIN_MAINT_URL, future=True)
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        engine.dispose()
    except Exception:  # noqa: BLE001 - any connection failure means "no DB"
        return False
    return True


_DB_AVAILABLE = _db_is_reachable()


def requires_db() -> None:
    if not _DB_AVAILABLE:
        pytest.skip("PostgreSQL test database is not reachable")


@pytest.fixture(scope="session")
def database() -> None:
    requires_db()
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
    requires_db()
    engine = create_engine(ADMIN_TEST_URL, future=True)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def admin_session_factory(admin_engine):
    requires_db()
    return sessionmaker(bind=admin_engine, expire_on_commit=False)


@pytest.fixture(scope="session")
def runtime_engine():
    requires_db()
    engine = create_engine(RUNTIME_TEST_URL, pool_size=3, max_overflow=0, future=True)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
@pytest.mark.asyncio
async def clean_state(database, admin_engine):
    requires_db()
    from app.modules.documents.storage import get_storage

    with admin_engine.begin() as connection:
        connection.execute(text(TRUNCATE_SQL))
    import redis.asyncio as aioredis

    login_throttle.clear()
    # Flush the dedicated test DB through a short-lived client on the current
    # loop, so we never depend on the app's long-lived client here.
    redis_client = aioredis.Redis.from_url(os.environ["REDIS_URL"])
    await redis_client.flushdb()
    await redis_client.aclose()
    storage = get_storage()
    storage.clear()
    yield
    login_throttle.clear()
    redis_client = aioredis.Redis.from_url(os.environ["REDIS_URL"])
    await redis_client.flushdb()
    await redis_client.aclose()


@pytest.fixture(autouse=True)
@pytest.mark.asyncio
async def reset_redis_degraded_state():
    from app.core.rate_limit import redis_login_limiter

    redis_login_limiter._degraded_since = None
    yield
    redis_login_limiter._degraded_since = None


@pytest.fixture
def client():
    requires_db()
    from app.core import redis as redis_module

    redis_module.init_redis()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def client_no_raise():
    requires_db()
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def register_user(client):
    requires_db()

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
    requires_db()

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
    requires_db()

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
