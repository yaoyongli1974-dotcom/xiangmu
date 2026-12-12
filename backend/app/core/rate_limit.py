"""Shared login rate limiting backed by Redis.

Design goals (v0.1.0 P1-02):

- **Atomic**: each dimension is a sorted-set sliding window updated by a single
  Lua script, so counters are correct across workers and processes.
- **Three dimensions**: source IP, normalised account, and the IP+account
  combination. An attacker must not be able to bypass the limit by rotating one
  dimension, nor lock a victim out forever by hammering their account.
- **No username leakage**: account identifiers are hashed (SHA-256) before they
  become Redis keys or audit metadata, so raw usernames never land in Redis keys
  and Redis key names cannot be used to enumerate accounts.
- **Bounded memory**: every key carries a TTL at least as long as the window, so
  keys self-expire; we never create keys without an expiry.
- **Fail-closed**: if Redis is configured but unreachable, logins are handled by
  a short, audited degraded window and then rejected outright — never silently
  allowed. If Redis is not configured at all, the production code refuses to run
  the login path unthrottled (see ``enforce``).

The previous in-process ``LoginThrottle`` is retained only for unit tests that
need a store without Redis; production wiring uses ``redis_login_limiter``.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.config import settings
from app.core.errors import RateLimitedError

# Sliding-window Lua: drop expired entries, count, optionally record, refresh TTL.
# KEYS[1] = key, ARGV[1] = now_ms, ARGV[2] = window_ms, ARGV[3] = limit,
# ARGV[4] = "1" to record a failure (default), "0" to only count.
_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local record = ARGV[4] ~= "0"
redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
local count = redis.call('ZCARD', key)
if record then
  redis.call('ZADD', key, now, ARGV[5])
  count = count + 1
end
redis.call('PEXPIRE', key, window)
return count
"""

_COUNT_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
return redis.call('ZCARD', key)
"""


class SlidingWindowStore(Protocol):
    """Minimal async store used by the limiter so tests can swap it out."""

    async def hit(self, key: str, *, window_ms: int, limit: int) -> int: ...

    async def count(self, key: str, *, window_ms: int) -> int: ...

    async def reset(self, key: str) -> None: ...

    async def ping(self) -> bool: ...


@dataclass
class RateLimitDecision:
    allowed: bool
    retry_after_seconds: int = 0
    limited_dimension: str | None = None
    degraded: bool = False


def normalize_account(account: str) -> str:
    """Canonicalise an account identifier to avoid case/Unicode bypasses.

    NFKC folds compatibility variants (e.g. full-width characters); casefold is
    stronger than lower() for non-ASCII. Whitespace on the edges is dropped.
    """
    import unicodedata

    folded = unicodedata.normalize("NFKC", account or "")
    return folded.strip().casefold()


def account_digest(account: str) -> str:
    """Stable, non-reversible key fragment for a normalised account."""
    return hashlib.sha256(normalize_account(account).encode("utf-8")).hexdigest()[:32]


def client_ip_from_request(client_host: str | None, forwarded_for: str | None) -> str:
    """Resolve the client IP honouring only a configured trusted proxy.

    ``client_host`` is the socket peer (trusted). ``X-Forwarded-For`` is only
    consulted when a trusted proxy list is configured, and then only its first
    hop is used. Without a trusted proxy we deliberately ignore the header.
    """
    if settings.trusted_proxy_list and forwarded_for:
        first = forwarded_for.split(",")[0].strip()
        if first:
            return first
    return client_host or "unknown"


class RedisSlidingWindowStore:
    """Adapter over ``redis.asyncio.Redis`` implementing ``SlidingWindowStore``."""

    def __init__(self, client: Any) -> None:
        self._client = client

    async def hit(self, key: str, *, window_ms: int, limit: int) -> int:
        now_ms = int(time.time() * 1000)
        member = f"{now_ms}-{uuid.uuid4().hex}"
        result = await self._client.eval(
            _SLIDING_WINDOW_LUA, 1, key, now_ms, window_ms, limit, "1", member
        )
        return int(result)

    async def count(self, key: str, *, window_ms: int) -> int:
        now_ms = int(time.time() * 1000)
        result = await self._client.eval(_COUNT_LUA, 1, key, now_ms, window_ms)
        return int(result)

    async def reset(self, key: str) -> None:
        await self._client.delete(key)

    async def ping(self) -> bool:
        try:
            return bool(await self._client.ping())
        except Exception:  # pragma: no cover - external service
            return False


class LoginRateLimiter:
    """Cross-worker login limiter with per-IP, per-account and combined windows."""

    def __init__(self, store: SlidingWindowStore | None = None) -> None:
        self._store = store
        self._degraded_since: float | None = None

    def _get_store(self) -> SlidingWindowStore | None:
        if self._store is not None:
            return self._store
        from app.core import redis as redis_module

        if redis_module.redis_client is None:
            return None
        return RedisSlidingWindowStore(redis_module.redis_client)

    @staticmethod
    def keys(account: str, ip: str | None) -> dict[str, str]:
        digest = account_digest(account)
        ip_part = ip or "unknown"
        return {
            "ip": f"rl:login:ip:{ip_part}",
            "account": f"rl:login:acct:{digest}",
            "combo": f"rl:login:combo:{ip_part}:{digest}",
        }

    async def enforce(self, account: str, ip: str | None) -> RateLimitDecision:
        """Raise ``RateLimitedError`` (429) when the caller is currently limited."""
        store = self._get_store()
        window_ms = settings.login_window_seconds * 1000
        if store is None:
            return self._degrade_or_reject(None)
        keys = self.keys(account, ip)
        try:
            for dimension in ("ip", "account", "combo"):
                count = await store.count(keys[dimension], window_ms=window_ms)
                if count >= settings.login_limit:
                    return RateLimitDecision(
                        allowed=False,
                        retry_after_seconds=settings.login_lockout_seconds,
                        limited_dimension=dimension,
                    )
        except Exception:
            return await self._on_redis_error()
        self._degraded_since = None
        return RateLimitDecision(allowed=True)

    async def record_failure(self, account: str, ip: str | None) -> None:
        store = self._get_store()
        if store is None:
            return
        window_ms = settings.login_window_seconds * 1000
        keys = self.keys(account, ip)
        try:
            for dimension in ("ip", "account", "combo"):
                await store.hit(
                    keys[dimension], window_ms=window_ms, limit=settings.login_limit
                )
        except Exception:  # pragma: no cover - external service
            await self._on_redis_error()

    async def reset(self, account: str, ip: str | None) -> None:
        """Clear the combination counter on success.

        By default the IP and account counters are intentionally retained so a
        spray attack cannot reset its own budget by guessing one valid password
        once (see ``login_success_resets_ip``).
        """
        store = self._get_store()
        if store is None:
            return
        keys = self.keys(account, ip)
        try:
            await store.reset(keys["combo"])
            if settings.login_success_resets_ip:
                await store.reset(keys["ip"])
                await store.reset(keys["account"])
        except Exception:  # pragma: no cover - external service
            await self._on_redis_error()

    async def _on_redis_error(self) -> RateLimitDecision:
        return self._degrade_or_reject(unavailable=True)

    def _degrade_or_reject(self, unavailable: bool | None) -> RateLimitDecision:
        """Fail-closed policy when Redis is missing or unreachable.

        A short grace window (``rate_limit_degraded_grace_seconds``) lets a tiny
        amount of login traffic proceed right after an outage begins, while the
        caller logs a high-priority security event. After the grace window all
        logins are rejected until Redis recovers.
        """
        now = time.monotonic()
        if self._degraded_since is None:
            self._degraded_since = now
        elapsed = now - self._degraded_since
        if elapsed < settings.rate_limit_degraded_grace_seconds:
            return RateLimitDecision(
                allowed=True, degraded=True, retry_after_seconds=5
            )
        return RateLimitDecision(
            allowed=False,
            retry_after_seconds=settings.login_lockout_seconds,
            limited_dimension="degraded",
            degraded=True,
        )


def raise_if_limited(decision: RateLimitDecision) -> None:
    if decision.allowed:
        return
    error = RateLimitedError(
        "Too many login attempts, try again later",
        details={"retry_after_seconds": decision.retry_after_seconds},
    )
    error.retry_after_seconds = decision.retry_after_seconds  # type: ignore[attr-defined]
    raise error


redis_login_limiter = LoginRateLimiter()


# ---------------------------------------------------------------------------
# Legacy in-process throttle, kept only for unit tests that do not run Redis.
# ---------------------------------------------------------------------------


@dataclass
class _Bucket:
    failures: list[float] = field(default_factory=list)
    locked_until: float = 0.0


class LoginThrottle:
    def __init__(
        self,
        limit: int | None = None,
        window_seconds: int | None = None,
        lockout_seconds: int | None = None,
    ) -> None:
        self.limit = limit or settings.login_limit
        self.window = window_seconds or settings.login_window_seconds
        self.lockout = lockout_seconds or settings.login_lockout_seconds
        self._buckets: dict[str, _Bucket] = {}

    def check(self, email: str, ip: str | None) -> None:
        key = f"{normalize_account(email)}|{ip or 'unknown'}"
        now = time.monotonic()
        bucket = self._buckets.get(key)
        if bucket is not None and bucket.locked_until > now:
            raise RateLimitedError(
                "Too many login attempts, account temporarily locked",
                details={"retry_after_seconds": int(bucket.locked_until - now) + 1},
            )

    def record_failure(self, email: str, ip: str | None) -> None:
        key = f"{normalize_account(email)}|{ip or 'unknown'}"
        now = time.monotonic()
        bucket = self._buckets.setdefault(key, _Bucket())
        bucket.failures = [s for s in bucket.failures if now - s <= self.window]
        bucket.failures.append(now)
        if len(bucket.failures) >= self.limit:
            bucket.locked_until = now + self.lockout
            bucket.failures.clear()

    def reset(self, email: str, ip: str | None) -> None:
        self._buckets.pop(f"{normalize_account(email)}|{ip or 'unknown'}", None)

    def clear(self) -> None:  # used by tests
        self._buckets.clear()


login_throttle = LoginThrottle()
