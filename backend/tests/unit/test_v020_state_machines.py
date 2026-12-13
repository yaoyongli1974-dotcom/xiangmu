"""Domain unit tests: v0.2.0 project, task and issue state machines.

Pure Python -- no database required.
"""

from __future__ import annotations

from app.modules.issues.schemas import ISSUE_TRANSITIONS
from app.modules.issues.schemas import can_transition as issue_can
from app.modules.project.schemas import PROJECT_TRANSITIONS
from app.modules.project.schemas import can_transition as project_can
from app.modules.tasks.schemas import TASK_TRANSITIONS
from app.modules.tasks.schemas import can_transition as task_can


def test_project_transition_truth_table():
    # Every stated transition must be legal.
    for from_status, targets in PROJECT_TRANSITIONS.items():
        for to_status in targets:
            assert project_can(from_status, to_status), (from_status, to_status)
    # Every legal move must be declared.
    states = set(PROJECT_TRANSITIONS)
    for from_status in states:
        for to_status in states:
            if from_status != to_status:
                assert project_can(from_status, to_status) == (
                    to_status in PROJECT_TRANSITIONS[from_status]
                ), (from_status, to_status)


def test_archived_project_is_terminal():
    # A completed project can only go to archived; archived cannot be reopened.
    assert project_can("completed", "archived")
    assert not project_can("completed", "active")
    assert not project_can("archived", "active")
    assert not project_can("archived", "completed")
    assert PROJECT_TRANSITIONS["archived"] == set()


def test_cancelled_project_is_terminal():
    assert not project_can("cancelled", "active")
    assert PROJECT_TRANSITIONS["cancelled"] == set()


def test_direct_status_patch_is_not_a_transition_path():
    # The lifecycle is domain-service enforced; active cannot come from draft.
    assert not project_can("draft", "active")
    assert not project_can("active", "archived")
    assert not project_can("suspended", "completed")


def test_project_transitions_are_acyclic_and_complete():
    expected = {
        "draft": {"planned", "cancelled"},
        "planned": {"active", "cancelled"},
        "active": {"suspended", "completed"},
        "suspended": {"active", "cancelled"},
        "completed": {"archived"},
        "archived": set(),
        "cancelled": set(),
    }
    assert PROJECT_TRANSITIONS == expected


def test_task_transition_truth_table():
    states = set(TASK_TRANSITIONS)
    for from_status in states:
        for to_status in states:
            if from_status != to_status:
                assert task_can(from_status, to_status) == (
                    to_status in TASK_TRANSITIONS[from_status]
                ), (from_status, to_status)


def test_task_known_transitions():
    assert task_can("todo", "in_progress")
    assert task_can("todo", "cancelled")
    assert task_can("in_progress", "blocked")
    assert task_can("blocked", "in_progress")
    assert task_can("in_progress", "completed")
    # completed/cancelled can be reopened to todo for corrections.
    assert task_can("completed", "todo")
    assert task_can("cancelled", "todo")
    assert not task_can("todo", "blocked")
    assert not task_can("blocked", "completed")
    assert not task_can("blocked", "todo")


def test_issue_transition_truth_table():
    states = set(ISSUE_TRANSITIONS)
    for from_status in states:
        for to_status in states:
            if from_status != to_status:
                assert issue_can(from_status, to_status) == (
                    to_status in ISSUE_TRANSITIONS[from_status]
                ), (from_status, to_status)


def test_issue_known_transitions():
    assert issue_can("open", "in_progress")
    assert issue_can("open", "resolved")
    assert issue_can("in_progress", "resolved")
    assert issue_can("in_progress", "closed")
    assert issue_can("resolved", "closed")
    # closed can be reopened to open.
    assert issue_can("closed", "open")
    assert not issue_can("open", "open")
    assert not issue_can("resolved", "in_progress")
    assert not issue_can("closed", "resolved")


def test_no_self_transitions():
    for table in (PROJECT_TRANSITIONS, TASK_TRANSITIONS, ISSUE_TRANSITIONS):
        for state, targets in table.items():
            assert state not in targets
