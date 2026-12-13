"""Issue HTTP endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.core.tenant_dependencies import TenantAccess, tenant_access
from app.modules.issues import service
from app.modules.issues.schemas import (
    IssueCommentOut,
    IssueCreate,
    IssueOut,
    IssueStatusHistoryOut,
    IssueTransitionRequest,
    IssueUpdate,
)

router = APIRouter(prefix="/issues", tags=["issues"])


@router.get("/projects/{project_id}/issues", response_model=list[IssueOut])
def list_project_issues(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("project.issue.read")),
    status_filter: str | None = Query(default=None, alias="status"),
    assignee_id: uuid.UUID | None = Query(default=None, alias="assignee_id"),
) -> list[IssueOut]:
    return service.list_issues(
        access.session,
        access.principal.tenant_id,
        project_id,
        status=status_filter,
        assignee_id=assignee_id,
    )


@router.post(
    "/projects/{project_id}/issues",
    response_model=IssueOut,
    status_code=status.HTTP_201_CREATED,
)
def create_issue(
    project_id: uuid.UUID,
    payload: IssueCreate,
    access: TenantAccess = Depends(tenant_access("project.issue.manage")),
) -> IssueOut:
    return service.create_issue(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/{issue_id}", response_model=IssueOut)
def get_issue(
    issue_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("project.issue.read")),
) -> IssueOut:
    return service.get_issue(access.session, access.principal.tenant_id, issue_id)


@router.patch("/{issue_id}", response_model=IssueOut)
def update_issue(
    issue_id: uuid.UUID,
    payload: IssueUpdate,
    access: TenantAccess = Depends(tenant_access("project.issue.manage")),
) -> IssueOut:
    return service.update_issue(
        access.session,
        access.principal.tenant_id,
        issue_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/{issue_id}/transition", response_model=IssueOut)
def transition_issue(
    issue_id: uuid.UUID,
    payload: IssueTransitionRequest,
    access: TenantAccess = Depends(tenant_access("project.issue.manage")),
) -> IssueOut:
    return service.transition_issue(
        access.session,
        access.principal.tenant_id,
        issue_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post(
    "/{issue_id}/comments",
    response_model=IssueCommentOut,
    status_code=status.HTTP_201_CREATED,
)
def add_comment(
    issue_id: uuid.UUID,
    payload: dict[str, str],
    access: TenantAccess = Depends(tenant_access("project.issue.manage")),
) -> IssueCommentOut:
    content = payload.get("content", "")
    if not content.strip():
        from fastapi import HTTPException

        raise HTTPException(status_code=422, detail="content must not be empty")
    return service.add_comment(
        access.session,
        access.principal.tenant_id,
        issue_id,
        content,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/{issue_id}/history", response_model=list[IssueStatusHistoryOut])
def list_issue_history(
    issue_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("project.issue.read")),
) -> list[IssueStatusHistoryOut]:
    return service.list_issue_history(access.session, access.principal.tenant_id, issue_id)
