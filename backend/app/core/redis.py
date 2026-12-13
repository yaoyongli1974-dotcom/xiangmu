"""Redis connection management for shared, cross-worker state.

Only the login rate limiter uses Redis in v0.1.0. The client is created once at
application startup and reused; a missing or unreachable Redis is treated as a
security-relevant degradation, never as "just allow the request".

The client is exposed as ``redis_client`` (``redis.asyncio.Redis`` | None) and
is created/closed by the app lifespan in ``app.main``.
"""

from __future__ import annotations

import asyncio
import logging

from redis.asyncio import Redis
from redis.asyncio.connection import ConnectionPool

from app.core.config import settings

logger = logging.getLogger(__name__)

redis_client: Redis | None = None
_pool: ConnectionPool | None = None
_loop: object | None = None


def init_redis() -> Redis | None:
    """Create (or reuse) the shared client for the running event loop.

    The client is rebuilt when the loop identity changes (e.g. between test
    cases, each of which gets a fresh loop) so sockets are never bound to a dead
    loop. In production the loop is stable for the process lifetime.
    """
    global redis_client, _pool, _loop
    if not settings.redis_url:
        logger.warning("REDIS_URL not set; shared login rate limiting is disabled")
        return None
    try:
        running_loop: object | None = asyncio.get_running_loop()
    except RuntimeError:  # pragma: no cover - import/CLI use
        running_loop = None
    if redis_client is not None and _loop is running_loop:
        return redis_client
    _loop = running_loop
    _pool = ConnectionPool.from_url(
        settings.redis_url,
        max_connections=settings.redis_max_connections,
        socket_connect_timeout=settings.redis_connect_timeout_seconds,
        socket_timeout=settings.redis_socket_timeout_seconds,
        socket_keepalive=True,
        health_check_interval=30,
        decode_responses=True,
    )
    redis_client = Redis(connection_pool=_pool)
    return redis_client


async def close_redis() -> None:
    global redis_client, _pool, _loop
    client, pool = redis_client, _pool
    redis_client = None
    _pool = None
    _loop = None
    if client is not None:
        await client.aclose()
    if pool is not None:
        await pool.disconnect()


async def ping_redis() -> bool:
    """Return True only when Redis answers PING. Never raises."""
    if redis_client is None:
        return False
    try:
        return bool(await redis_client.ping())
    except Exception as exc:  # pragma: no cover - depends on external service
        # Log only the exception type and a short classification; never the URL,
        # password or full message (which may embed the connection string).
        logger.warning("redis.ping_failed error_type=%s", type(exc).__name__)
        return False
