"""In-process login throttle.

Deliberately Redis-free for the single-process v0.1.0 scope: counters live in
this process only, so multi-worker deployments must move this to a shared
store. Lockout is per (normalized email, source IP) pair.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from app.core.config import settings
from app.core.errors import RateLimitedError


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
        self._lock = threading.Lock()

    @staticmethod
    def key(email: str, ip: str | None) -> str:
        return f"{email.strip().lower()}|{ip or 'unknown'}"

    def check(self, email: str, ip: str | None) -> None:
        key = self.key(email, ip)
        now = time.monotonic()
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                return
            if bucket.locked_until > now:
                raise RateLimitedError(
                    "Too many login attempts, account temporarily locked",
                    details={"retry_after_seconds": int(bucket.locked_until - now) + 1},
                )

    def record_failure(self, email: str, ip: str | None) -> None:
        key = self.key(email, ip)
        now = time.monotonic()
        with self._lock:
            bucket = self._buckets.setdefault(key, _Bucket())
            bucket.failures = [
                stamp for stamp in bucket.failures if now - stamp <= self.window
            ]
            bucket.failures.append(now)
            if len(bucket.failures) >= self.limit:
                bucket.locked_until = now + self.lockout
                bucket.failures.clear()

    def reset(self, email: str, ip: str | None) -> None:
        with self._lock:
            self._buckets.pop(self.key(email, ip), None)

    def clear(self) -> None:  # used by tests
        with self._lock:
            self._buckets.clear()


login_throttle = LoginThrottle()
