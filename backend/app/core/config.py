"""Application settings, loaded from environment / .env via pydantic-settings."""

from __future__ import annotations

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    env: str = "local"
    # Runtime connection. Deliberately expected to be the non-owner app_runtime role
    # so row level security cannot be bypassed by the application.
    database_url: str = (
        "postgresql+psycopg://app_runtime:app_runtime_pw@localhost:55432/xiangmu"
    )
    # DDL connection used by Alembic only (may be superuser/migration_owner).
    migration_database_url: str | None = None

    jwt_secret: str = "dev-only-change-me-32-bytes-minimum"
    jwt_algorithm: str = "HS256"
    jwt_ttl: int = 900  # access token lifetime, seconds
    refresh_ttl: int = 604800  # refresh token / session lifetime, seconds

    cors_origins: str = ""
    storage_dir: str = "./var/storage"
    upload_max_bytes: int = 10 * 1024 * 1024
    bcrypt_rounds: int = 12
    max_page_size: int = 100

    login_limit: int = 5
    login_window_seconds: int = 300

    # Refresh-token cookie. Secure defaults to True and is only relaxed for
    # plain-HTTP local development.
    cookie_secure: bool = True
    cookie_domain: str | None = None
    access_cookie_ttl: int = 900
    session_cookie_ttl: int = 28800

    @field_validator("cookie_secure", mode="before")
    @classmethod
    def _cookie_secure(cls, value: object) -> object:
        return value
    login_lockout_seconds: int = 900
    login_success_resets_ip: bool = False
    # Trusted reverse proxies whose X-Forwarded-For we accept. Empty means the
    # header is ignored and the socket peer address is used (safe default).
    trusted_proxies: str = ""

    # Shared login rate limiting. When REDIS_URL is blank the limiter falls back
    # to fail-closed behaviour for the login endpoint (see rate_limit.py).
    redis_url: str = ""
    redis_max_connections: int = 32
    redis_connect_timeout_seconds: float = 1.0
    redis_socket_timeout_seconds: float = 1.0
    # How long a degraded (Redis-down) window may last before logins are
    # rejected outright instead of being counted in the local fallback.
    rate_limit_degraded_grace_seconds: int = 60

    seed_demo: int = 0

    @field_validator("migration_database_url", mode="before")
    @classmethod
    def _blank_url_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def trusted_proxy_list(self) -> list[str]:
        return [item.strip() for item in self.trusted_proxies.split(",") if item.strip()]

    @property
    def effective_migration_url(self) -> str:
        return self.migration_database_url or self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
