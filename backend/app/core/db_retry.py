"""Bounded retry for transaction-level PostgreSQL retryable errors.

Only two SQLSTATE classes are retried:

* ``40P01`` deadlock_detected
* ``40001`` serialization_failure

Every retry opens a *new* Session/transaction. A failed transaction is rolled
back and closed before the next attempt; nothing is ever executed on a session
whose transaction has aborted. Non-retryable errors (constraint violations,
permission errors, validation errors, ...) are never retried.
"""

from __future__ import annotations

import random
import time
import uuid
from collections.abc import Callable

from sqlalchemy.orm import Session

RETRYABLE_SQLSTATES = frozenset({"40P01", "40001"})


def sqlstate_of(exc: BaseException) -> str | None:
    """Extract a PostgreSQL SQLSTATE from SQLAlchemy/psycopg exception chains."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        for candidate in (current, getattr(current, "orig", None)):
            if candidate is None:
                continue
            state = getattr(candidate, "sqlstate", None) or getattr(
                candidate, "pgcode", None
            )
            if isinstance(state, str) and state:
                return state
        current = current.__cause__ or current.__context__
    return None


def is_retryable_db_error(exc: BaseException) -> bool:
    return sqlstate_of(exc) in RETRYABLE_SQLSTATES


def run_with_retry[T](
    session_factory: Callable[[], Session],
    operation: Callable[[Session], T],
    *,
    max_attempts: int = 3,
    base_delay: float = 0.05,
    sleep: Callable[[float], None] = time.sleep,
    random_fn: Callable[[], float] = random.random,
) -> T:
    """Run ``operation`` in a fresh transaction, retrying only 40P01/40001.

    ``operation`` owns commit/rollback semantics for its business transaction.
    On a retryable failure this helper rolls the session back, closes it and
    invokes ``session_factory()`` again so the next attempt starts with a clean
    transaction (and fresh RLS ``SET LOCAL`` binding).
    """
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")
    attempt = 0
    while True:
        attempt += 1
        session = session_factory()
        try:
            return operation(session)
        except Exception as exc:
            try:
                session.rollback()
            except Exception:  # pragma: no cover - defensive cleanup
                pass
            if not is_retryable_db_error(exc) or attempt >= max_attempts:
                raise
            if base_delay > 0:
                sleep(base_delay * (2 ** (attempt - 1)) * (0.5 + random_fn() / 2))
        finally:
            session.close()


def new_idempotency_token() -> str:
    """Opaque token helper for callers composing retry-safe request keys."""
    return uuid.uuid4().hex


__all__ = [
    "RETRYABLE_SQLSTATES",
    "is_retryable_db_error",
    "new_idempotency_token",
    "run_with_retry",
    "sqlstate_of",
]
