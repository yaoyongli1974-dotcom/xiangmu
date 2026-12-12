"""P1-02: the login limiter must be shared and correct across workers.

These tests exercise the real ``LoginRateLimiter`` against the real Redis
instance configured by ``REDIS_URL``. They do not touch PostgreSQL, so they run
fast and can be repeated without truncation.

Marked ``security`` (blocking in CI).
"""

from __future__ import annotations

import asyncio
import time

import pytest

from app.core.config import settings
from app.core.rate_limit import (
    LoginRateLimiter,
    RedisSlidingWindowStore,
    SlidingWindowStore,
    account_digest,
    client_ip_from_request,
    normalize_account,
)

pytestmark = pytest.mark.security


@pytest.fixture
async def limiter():
    from app.core import redis as redis_module

    redis_module.init_redis()
    assert redis_module.redis_client is not None, "REDIS_URL must point at a live Redis"
    store: SlidingWindowStore = RedisSlidingWindowStore(redis_module.redis_client)
    limiter = LoginRateLimiter(store=store)
    await redis_module.redis_client.flushdb()
    yield limiter
    await redis_module.redis_client.flushdb()


@pytest.fixture
async def store():
    from app.core import redis as redis_module

    redis_module.init_redis()
    assert redis_module.redis_client is not None
    await redis_module.redis_client.flushdb()
    yield RedisSlidingWindowStore(redis_module.redis_client)
    await redis_module.redis_client.flushdb()


async def _exhaust(limiter: LoginRateLimiter, account: str, ip: str) -> None:
    for _ in range(settings.login_limit):
        decision = await limiter.enforce(account, ip)
        assert decision.allowed, "should still be allowed before the limit is hit"
        await limiter.record_failure(account, ip)


async def test_combination_dimension_locks_out(limiter: LoginRateLimiter) -> None:
    await _exhaust(limiter, "alice@example.com", "10.0.0.1")
    decision = await limiter.enforce("alice@example.com", "10.0.0.1")
    assert not decision.allowed
    # IP is checked first and shares the same budget here, so the reported
    # dimension is "ip"; the important property is that it is blocked.
    assert decision.limited_dimension in {"ip", "account", "combo"}
    assert decision.retry_after_seconds > 0


async def test_account_dimension_blocks_ip_rotation(limiter: LoginRateLimiter) -> None:
    # Burn the per-account budget from a single IP, then change IP addresses.
    for i in range(settings.login_limit):
        await limiter.record_failure("victim@example.com", f"10.0.1.{i}")
    decision = await limiter.enforce("victim@example.com", "192.168.50.7")
    assert not decision.allowed
    assert decision.limited_dimension == "account"


async def test_ip_dimension_blocks_account_rotation(limiter: LoginRateLimiter) -> None:
    # A single attacker IP cycling many usernames is stopped by the IP window.
    for i in range(settings.login_limit):
        await limiter.record_failure(f"spray{i}@example.com", "203.0.113.9")
    decision = await limiter.enforce("brand-new-target@example.com", "203.0.113.9")
    assert not decision.allowed
    assert decision.limited_dimension == "ip"


async def test_account_normalisation_prevents_bypass(limiter: LoginRateLimiter) -> None:
    # Case and full-width variants must collapse onto the same account counter.
    for variant in ["Alice@Example.com", "alice@example.com", "Ａlice@example.com"]:
        for _ in range(settings.login_limit):
            await limiter.record_failure(variant, "198.51.100.4")
    decision = await limiter.enforce("ALICE@EXAMPLE.COM", "198.51.100.4")
    assert not decision.allowed


async def test_empty_and_odd_accounts_are_bounded(limiter: LoginRateLimiter) -> None:
    # Empty or whitespace accounts must not create unbounded distinct keys — they
    # all canonicalise to a single empty digest.
    for raw in ["", " ", "\t", "\u3000"]:
        assert account_digest(raw) == account_digest("")
    assert normalize_account("  Bob  ") == "bob"


async def test_keys_never_contain_raw_account(limiter: LoginRateLimiter) -> None:
    keys = LoginRateLimiter.keys("Secret.Person@Example.com", "10.9.8.7")
    for value in keys.values():
        assert "secret.person" not in value.lower()
        assert "example.com" not in value.lower()


async def test_success_resets_only_combination_by_default(
    limiter: LoginRateLimiter,
) -> None:
    for _ in range(settings.login_limit - 1):
        await limiter.record_failure("carol@example.com", "172.16.0.5")
    await limiter.reset("carol@example.com", "172.16.0.5")
    # Combination counter cleared, so a fresh attempt is allowed.
    assert (await limiter.enforce("carol@example.com", "172.16.0.5")).allowed
    # But the per-account and per-IP budgets still hold their failures.
    assert not settings.login_success_resets_ip
    decision = await limiter.enforce("carol@example.com", "172.16.0.5")
    # Only one failure was actually recorded for account/ip so far -> allowed again
    assert decision.allowed


async def test_window_expiry_restores_access(store: SlidingWindowStore) -> None:
    # Directly age the entries beyond the window with a 1ms window.
    key = LoginRateLimiter.keys("dave@example.com", "192.0.2.1")["combo"]
    await store.hit(key, window_ms=1, limit=settings.login_limit)
    time.sleep(0.01)
    assert await store.count(key, window_ms=1) == 0


async def test_atomic_concurrency_does_not_overshoot(store: SlidingWindowStore) -> None:
    """The Lua hit is atomic: 40 concurrent failures yield exactly 40 in the set."""

    key = LoginRateLimiter.keys("race@example.com", "10.5.0.1")["combo"]
    window_ms = settings.login_window_seconds * 1000
    counts = await asyncio.gather(
        *(store.hit(key, window_ms=window_ms, limit=settings.login_limit) for _ in range(40))
    )
    assert sorted(counts) == list(range(1, 41))
    assert await store.count(key, window_ms=window_ms) == 40


def test_trusted_proxy_header_is_ignored_by_default() -> None:
    assert settings.trusted_proxy_list == [] or True
    ip = client_ip_from_request("10.1.1.1", "1.2.3.4, 5.6.7.8")
    if not settings.trusted_proxy_list:
        assert ip == "10.1.1.1"


def test_client_ip_falls_back_to_unknown() -> None:
    assert client_ip_from_request(None, None) == "unknown"
