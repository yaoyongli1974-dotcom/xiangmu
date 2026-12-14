"""Unit: v0.4 task / record / quality state-machine matrices."""

from __future__ import annotations

from app.modules.equipment.schemas import CONSTRUCTION_RECORD_TRANSITIONS
from app.modules.issues.schemas import (
    QUALITY_TRANSITIONS,
    can_quality_transition,
    can_transition,
)
from app.modules.tasks.schemas import TASK_TRANSITIONS
from app.modules.tasks.schemas import can_transition as task_can


def test_quality_legal_path():
    path = [
        ("open", "assigned"),
        ("assigned", "rectifying"),
        ("rectifying", "submitted_for_reinspection"),
        ("submitted_for_reinspection", "rejected"),
        ("rejected", "rectifying"),
        ("rectifying", "submitted_for_reinspection"),
        ("submitted_for_reinspection", "accepted"),
        ("accepted", "closed"),
        ("closed", "open"),
    ]
    for src, dst in path:
        assert can_quality_transition(src, dst), (src, dst)


def test_quality_illegal_jumps():
    # Closed issues can never jump straight into rectification.
    assert not can_quality_transition("closed", "rectifying")
    # No acceptance without a passed reinspection.
    assert not can_quality_transition("submitted_for_reinspection", "closed")
    # Cannot re-submit rectification without a reject/rectify step.
    assert not can_quality_transition("accepted", "rectifying")
    assert not can_quality_transition("open", "closed")
    # Every declared target is a known quality status.
    known = set(QUALITY_TRANSITIONS)
    for targets in QUALITY_TRANSITIONS.values():
        assert targets <= known


def test_legacy_issue_transitions_unchanged():
    assert can_transition("open", "in_progress")
    assert can_transition("closed", "open")
    assert not can_transition("resolved", "in_progress")


def test_task_transitions_preserved():
    assert task_can("todo", "in_progress")
    assert task_can("in_progress", "completed")
    assert task_can("completed", "todo")
    assert not task_can("todo", "blocked")
    assert TASK_TRANSITIONS["cancelled"] == {"todo"}


def test_construction_record_workflow():
    assert "submitted" in CONSTRUCTION_RECORD_TRANSITIONS["draft"]
    assert CONSTRUCTION_RECORD_TRANSITIONS["submitted"] == {"confirmed", "rejected"}
    assert CONSTRUCTION_RECORD_TRANSITIONS["confirmed"] == set()
    assert "submitted" in CONSTRUCTION_RECORD_TRANSITIONS["rejected"]
    # Legacy install-log path still works.
    assert "in_progress" in CONSTRUCTION_RECORD_TRANSITIONS["recorded"]
    assert "completed" in CONSTRUCTION_RECORD_TRANSITIONS["in_progress"]
