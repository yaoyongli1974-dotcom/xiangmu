"""Unit: overdue computation semantics for tasks."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from app.modules.tasks.models import ProjectTask
from app.modules.tasks.service import _is_overdue


def _task(**kwargs) -> ProjectTask:
    return ProjectTask(status="todo", **kwargs)


def test_overdue_boundaries():
    today = date.today()
    assert _is_overdue(_task(due_date=today - timedelta(days=1)))
    assert not _is_overdue(_task(due_date=today))
    assert not _is_overdue(_task(due_date=today + timedelta(days=1)))
    assert not _is_overdue(_task())


def test_overdue_ignores_closed_tasks():
    yesterday = date.today() - timedelta(days=1)
    assert not _is_overdue(ProjectTask(status="completed", due_date=yesterday))
    assert not _is_overdue(ProjectTask(status="cancelled", due_date=yesterday))


def test_overdue_falls_back_to_planned_end():
    yesterday = datetime.now(timezone.utc) - timedelta(days=1)
    assert _is_overdue(_task(planned_end_at=yesterday))
