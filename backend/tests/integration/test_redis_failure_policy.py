"""P1-02: Redis outage must fail closed, not open.

We cannot kill the shared Redis the rest of the suite uses, so these tests drive
``LoginRateLimiter`` with a store that raises on every call and assert the
documented degradation policy:

- within a short grace window logins are allowed but flagged ``degraded`` and a
  high-priority security log line is emitted by the caller;
- once the grace window elapses logins are rejected (fail-closed);
- the limiter never blocks indefinitely and never raises an infrastructure error
  to the caller.

Marked ``security`` and also ``integration`` because it exercises the login path.
"""

from __future__ import annotations

import time

import pytest

from app.core.rate_limit import (
    LoginRateLimiter,
    RateLimitDecision,
    raise_if_limited,
)

pytestmark = [pytest.mark.security, pytest.mark.integration]


class DownStore:
    """Every operation raises, simulating an unreachable Redis."""

    async def hit(self, key: str, *, window_ms: int, limit: int) -> int:
        raise ConnectionError("redis down")

    async def count(self, key: str, *, window_ms: int) -> int:
        raise ConnectionError("redis down")

    async def reset(self, key: str) -> None:
        raise ConnectionError("redis down")

    async def ping(self) -> bool:
        return False


async def test_outage_within_grace_is_degraded_but_allowed() -> None:
    limiter = LoginRateLimiter(store=DownStore())  # type: ignore[arg-type]
    decision = await limiter.enforce("a@example.com", "10.0.0.1")
    assert decision.allowed
    assert decision.degraded
    assert decision.retry_after_seconds > 0


async def test_outage_after_grace_fails_closed(monkeypatch) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "rate_limit_degraded_grace_seconds", 0)
    limiter = LoginRateLimiter(store=DownStore())  # type: ignore[arg-type]
    decision = await limiter.enforce("a@example.com", "10.0.0.1")
    assert not decision.allowed
    assert decision.degraded
    assert decision.limited_dimension == "degraded"
    assert decision.retry_after_seconds > 0


async def test_grace_window_expires(monkeypatch) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "rate_limit_degraded_grace_seconds", 1)
    limiter = LoginRateLimiter(store=DownStore())  # type: ignore[arg-type]
    first = await limiter.enforce("a@example.com", "10.0.0.1")
    assert first.allowed
    time.sleep(1.1)
    second = await limiter.enforce("a@example.com", "10.0.0.1")
    assert not second.allowed


async def test_outage_never_raises_infrastructure_error() -> None:
    limiter = LoginRateLimiter(store=DownStore())  # type: ignore[arg-type]
    # A failing store must not surface as a 500-class exception.
    decision = await limiter.enforce("a@example.com", None)
    assert isinstance(decision, RateLimitDecision)
    await limiter.record_failure("a@example.com", None)  # must swallow


async def test_unset_redis_fails_closed_after_grace(monkeypatch) -> None:
    from app.core import redis as redis_module
    from app.core.config import settings

    monkeypatch.setattr(settings, "rate_limit_degraded_grace_seconds", 0)
    monkeypatch.setattr(redis_module, "redis_client", None)
    limiter = LoginRateLimiter(store=None)
    decision = await limiter.enforce("a@example.com", "10.0.0.1")
    assert not decision.allowed
    assert decision.degraded


def test_raise_if_limited_sets_retry_after() -> None:
    decision = RateLimitDecision(
        allowed=False, retry_after_seconds=42, limited_dimension="combo"
    )
    with pytest.raises(Exception) as excinfo:
        raise_if_limited(decision)
    assert getattr(excinfo.value, "retry_after_seconds", None) == 42
    assert excinfo.value.status_code == 429  # type: ignore[attr-defined]
