"""v0.6.0 unit tests: commissioning/acceptance validation and result derivation.

Pure logic only — no HTTP, no database. These pin down the rules that the
service layer relies on so a refactor cannot silently weaken them.
"""

from __future__ import annotations

import uuid

import pytest

from app.modules.commissioning.schemas import (
    AcceptanceCreate,
    AcceptanceDecision,
    CommissioningExecute,
    CommissioningTaskCreate,
)
from app.modules.commissioning.service import _derive_result

POINT_ID = uuid.uuid4()
SYSTEM_ID = uuid.uuid4()


# --- task creation ----------------------------------------------------------


def test_task_requires_at_least_one_target():
    with pytest.raises(ValueError, match="at least one of"):
        CommissioningTaskCreate(task_code="CT-1", name="t")
    # system + point together is fine: a point test usually names its system
    task = CommissioningTaskCreate(
        task_code="CT-1", name="t", system_id=SYSTEM_ID, point_id=POINT_ID
    )
    assert task.system_id == SYSTEM_ID
    assert task.point_id == POINT_ID


# --- execution payload ------------------------------------------------------


def test_execute_without_items_needs_a_result():
    with pytest.raises(ValueError, match="result is required"):
        CommissioningExecute(items=[])


def test_execute_task_level_result_cannot_be_not_applicable():
    with pytest.raises(ValueError, match="cannot be not_applicable"):
        CommissioningExecute(items=[], result="not_applicable")


def test_execute_failure_needs_issue_reference_or_data():
    with pytest.raises(ValueError, match="issue reference or issue data"):
        CommissioningExecute(items=[], result="fail")
    with pytest.raises(ValueError, match="issue reference or issue data"):
        CommissioningExecute(
            items=[{"item_id": uuid.uuid4(), "result": "fail"}],
        )
    # providing issue data satisfies the rule
    payload = CommissioningExecute(
        items=[{"item_id": uuid.uuid4(), "result": "fail"}],
        issue={"issue_code": "QI-1", "issue_title": "broken"},
    )
    assert payload.issue is not None
    # an existing issue reference also satisfies it
    payload = CommissioningExecute(
        items=[], result="fail", issue={"issue_id": uuid.uuid4()}
    )
    assert payload.issue.issue_id is not None


def test_issue_input_requires_reference_or_code_and_title():
    from app.modules.commissioning.schemas import CommissioningIssueInput

    with pytest.raises(ValueError, match="issue_id or"):
        CommissioningIssueInput()
    with pytest.raises(ValueError, match="issue_id or"):
        CommissioningIssueInput(issue_code="QI-1")
    ok = CommissioningIssueInput(issue_code="QI-1", issue_title="title")
    assert ok.issue_code == "QI-1"


# --- result derivation ------------------------------------------------------


def test_derive_result_prefers_failure_over_blocked():
    assert _derive_result(None, ["pass", "fail", "blocked"]) == "fail"
    assert _derive_result(None, ["pass", "blocked"]) == "blocked"
    assert _derive_result(None, ["pass", "not_applicable"]) == "pass"


def test_derive_result_rejects_all_not_applicable():
    with pytest.raises(Exception, match="not_applicable"):  # noqa: PT011
        _derive_result(None, ["not_applicable", "not_applicable"])


def test_derive_result_rejects_contradiction_with_supplied_value():
    with pytest.raises(Exception, match="contradicts"):  # noqa: PT011
        _derive_result("pass", ["fail"])
    # consistent values are accepted
    assert _derive_result("fail", ["fail"]) == "fail"


def test_derive_result_uses_supplied_value_when_no_items():
    assert _derive_result("blocked", []) == "blocked"


# --- acceptance -------------------------------------------------------------


def test_acceptance_requires_exactly_one_target():
    with pytest.raises(ValueError, match="exactly one of"):
        AcceptanceCreate(acceptance_code="AC-1", name="a")
    with pytest.raises(ValueError, match="exactly one of"):
        AcceptanceCreate(
            acceptance_code="AC-1", name="a", system_id=SYSTEM_ID, point_id=POINT_ID
        )
    ok = AcceptanceCreate(acceptance_code="AC-1", name="a", point_id=POINT_ID)
    assert ok.point_id == POINT_ID


def test_acceptance_decision_requires_reason_and_conclusion():
    with pytest.raises(ValueError, match="reject_reason is required"):
        AcceptanceDecision(decision="rejected", version=1)
    with pytest.raises(ValueError, match="conclusion is required"):
        AcceptanceDecision(decision="accepted", version=1)
    ok = AcceptanceDecision(decision="accepted", conclusion="合格", version=1)
    assert ok.decision == "accepted"
    rejected = AcceptanceDecision(
        decision="rejected", reject_reason="点位未测试", version=2
    )
    assert rejected.reject_reason == "点位未测试"
