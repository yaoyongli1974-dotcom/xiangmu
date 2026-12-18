"""Unit tests for bounded retry of PostgreSQL 40P01/40001 failures."""

from __future__ import annotations

import pytest

from app.core.db_retry import is_retryable_db_error, run_with_retry, sqlstate_of


class _Orig:
    def __init__(self, sqlstate: str):
        self.sqlstate = sqlstate


class _DBError(Exception):
    def __init__(self, sqlstate: str | None):
        super().__init__("db failure")
        if sqlstate is not None:
            self.orig = _Orig(sqlstate)


class _FakeSession:
    def __init__(self, name: int):
        self.name = name
        self.rolled_back = False
        self.closed = False

    def rollback(self) -> None:
        self.rolled_back = True

    def close(self) -> None:
        self.closed = True


def test_sqlstate_of_reads_orig_and_cause():
    exc = _DBError("40P01")
    assert sqlstate_of(exc) == "40P01"
    wrapped = RuntimeError("outer")
    wrapped.__cause__ = _DBError("40001")
    assert sqlstate_of(wrapped) == "40001"
    assert sqlstate_of(RuntimeError("plain")) is None


def test_only_deadlock_and_serialization_are_retryable():
    assert is_retryable_db_error(_DBError("40P01"))
    assert is_retryable_db_error(_DBError("40001"))
    assert not is_retryable_db_error(_DBError("23505"))
    assert not is_retryable_db_error(_DBError(None))
    assert not is_retryable_db_error(ValueError("x"))


def test_retry_opens_new_session_and_rolls_back_failed_one():
    sessions: list[_FakeSession] = []

    def factory() -> _FakeSession:
        session = _FakeSession(len(sessions))
        sessions.append(session)
        return session

    attempts = {"n": 0}

    def operation(session: _FakeSession) -> str:
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise _DBError("40P01")
        if attempts["n"] == 2:
            raise _DBError("40001")
        return f"ok-{session.name}"

    sleeps: list[float] = []
    result = run_with_retry(
        factory,
        operation,
        max_attempts=3,
        base_delay=0.01,
        sleep=sleeps.append,
        random_fn=lambda: 1.0,
    )
    assert result == "ok-2"
    assert len(sessions) == 3
    assert sessions[0].rolled_back and sessions[0].closed
    assert sessions[1].rolled_back and sessions[1].closed
    assert sessions[2].closed
    assert len(sleeps) == 2


def test_non_retryable_error_is_not_retried():
    sessions: list[_FakeSession] = []

    def factory() -> _FakeSession:
        session = _FakeSession(len(sessions))
        sessions.append(session)
        return session

    calls = {"n": 0}

    def operation(_session: _FakeSession) -> None:
        calls["n"] += 1
        raise _DBError("23505")

    with pytest.raises(_DBError):
        run_with_retry(factory, operation, max_attempts=3, base_delay=0)
    assert calls["n"] == 1
    assert len(sessions) == 1
    assert sessions[0].rolled_back and sessions[0].closed


def test_retry_is_bounded():
    sessions: list[_FakeSession] = []

    def factory() -> _FakeSession:
        session = _FakeSession(len(sessions))
        sessions.append(session)
        return session

    def operation(_session: _FakeSession) -> None:
        raise _DBError("40P01")

    with pytest.raises(_DBError):
        run_with_retry(factory, operation, max_attempts=2, base_delay=0)
    assert len(sessions) == 2
