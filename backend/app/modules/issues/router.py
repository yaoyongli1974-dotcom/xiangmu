"""Issue HTTP endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.core.pagination import Page, PageParams, pagination_params
from app.core.tenant_dependencies import (
    TenantAccess,
    project_access,
    project_access_by_row,
    row_project_id,
)
from app.modules.issues import service
from app.modules.issues.models import ProjectIssue
from app.modules.issues.schemas import (
    IssueAcceptRequest,
    IssueAssignRequest,
    IssueCommentAdd,
    IssueCommentOut,
    IssueCreate,
    IssueOut,
    IssueRectificationOut,
    IssueReinspectionOut,
    IssueReopenRequest,
    IssueStatusHistoryOut,
    IssueTransitionRequest,
    IssueUpdate,
    RectificationSubmit,
    ReinspectionSubmit,
)

router = APIRouter(tags=["issues"])


@router.get("/projects/{project_id}/issues", response_model=list[IssueOut])
def list_project_issues(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("project.issue.read")),
    status_filter: str | None = Query(default=None, alias="status"),
    assignee_id: uuid.UUID | None = Query(default=None, alias="assignee_id"),
    kind: str | None = Query(default=None),
    severity: str | None = Query(default=None),
) -> list[IssueOut]:
    return service.list_issues(
        access.session,
        access.principal.tenant_id,
        project_id,
        status=status_filter,
        assignee_id=assignee_id,
        kind=kind,
        severity=severity,
    )


@router.post(
    "/projects/{project_id}/issues",
    response_model=IssueOut,
    status_code=status.HTTP_201_CREATED,
)
def create_issue(
    project_id: uuid.UUID,
    payload: IssueCreate,
    access: TenantAccess = Depends(project_access("project.issue.manage")),
) -> IssueOut:
    return service.create_issue(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/issues/{issue_id}", response_model=IssueOut)
def get_issue(
    issue_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="issue_id",
            resource_type="issue",
            label="Issue",
            permission="project.issue.read",
            resolve=row_project_id(ProjectIssue),
        ),
    ),
) -> IssueOut:
    return service.get_issue(access.session, access.principal.tenant_id, issue_id)


@router.patch("/issues/{issue_id}", response_model=IssueOut)
def update_issue(
    issue_id: uuid.UUID,
    payload: IssueUpdate,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="issue_id",
            resource_type="issue",
            label="Issue",
            permission="project.issue.manage",
            resolve=row_project_id(ProjectIssue),
        ),
    ),
) -> IssueOut:
    return service.update_issue(
        access.session,
        access.principal.tenant_id,
        issue_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/issues/{issue_id}/transition", response_model=IssueOut)
def transition_issue(
    issue_id: uuid.UUID,
    payload: IssueTransitionRequest,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="issue_id",
            resource_type="issue",
            label="Issue",
            permission="project.issue.manage",
            resolve=row_project_id(ProjectIssue),
        ),
    ),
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
    "/issues/{issue_id}/comments",
    response_model=IssueCommentOut,
    status_code=status.HTTP_201_CREATED,
)
def add_comment(
    issue_id: uuid.UUID,
    payload: IssueCommentAdd,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="issue_id",
            resource_type="issue",
            label="Issue",
            permission="project.issue.manage",
            resolve=row_project_id(ProjectIssue),
        ),
    ),
) -> IssueCommentOut:
    return service.add_comment(
        access.session,
        access.principal.tenant_id,
        issue_id,
        payload.content,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/issues/{issue_id}/history", response_model=list[IssueStatusHistoryOut])
def list_issue_history(
    issue_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="issue_id",
            resource_type="issue",
            label="Issue",
            permission="project.issue.read",
            resolve=row_project_id(ProjectIssue),
        ),
    ),
) -> list[IssueStatusHistoryOut]:
    return service.list_issue_history(access.session, access.principal.tenant_id, issue_id)


@router.get("/projects/{project_id}/issues/page", response_model=Page[IssueOut])
def list_project_issues_page(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("project.issue.read")),
    params: PageParams = Depends(pagination_params),
    status_filter: str | None = Query(default=None, alias="status"),
    assignee_id: uuid.UUID | None = Query(default=None, alias="assignee_id"),
    kind: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    issue_type: str | None = Query(default=None),
    overdue: bool = Query(default=False),
) -> Page[IssueOut]:
    return service.list_issues_page(
        access.session,
        access.principal.tenant_id,
        project_id,
        params,
        status=status_filter,
        assignee_id=assignee_id,
        kind=kind,
        severity=severity,
        issue_type=issue_type,
        overdue=overdue,
    )


@router.post("/issues/{issue_id}/assign", response_model=IssueOut)
def assign_rectifier(
    issue_id: uuid.UUID,
    payload: IssueAssignRequest,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="issue_id",
            resource_type="issue",
            label="Issue",
            permission="quality.issue.assign",
            resolve=row_project_id(ProjectIssue),
        ),
    ),
) -> IssueOut:
    return service.assign_rectifier(
        access.session,
        access.principal.tenant_id,
        issue_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/issues/{issue_id}/rectify/start", response_model=IssueOut)
def start_rectification(
    issue_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="issue_id",
            resource_type="issue",
            label="Issue",
            permission="quality.issue.rectify",
            resolve=row_project_id(ProjectIssue),
        ),
    ),
) -> IssueOut:
    return service.start_rectification(
        access.session,
        access.principal.tenant_id,
        issue_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post(
    "/issues/{issue_id}/rectifications",
    response_model=IssueOut,
    status_code=status.HTTP_201_CREATED,
)
def submit_rectification(
    issue_id: uuid.UUID,
    payload: RectificationSubmit,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="issue_id",
            resource_type="issue",
            label="Issue",
            permission="quality.issue.rectify",
            resolve=row_project_id(ProjectIssue),
        ),
    ),
) -> IssueOut:
    return service.submit_rectification(
        access.session,
        access.principal.tenant_id,
        issue_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get(
    "/issues/{issue_id}/rectifications",
    response_model=list[IssueRectificationOut],
)
def list_rectifications(
    issue_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="issue_id",
            resource_type="issue",
            label="Issue",
            permission="project.issue.read",
            resolve=row_project_id(ProjectIssue),
        ),
    ),
) -> list[IssueRectificationOut]:
    return service.list_rectifications(
        access.session, access.principal.tenant_id, issue_id
    )


@router.post(
    "/issues/{issue_id}/reinspections",
    response_model=IssueOut,
    status_code=status.HTTP_201_CREATED,
)
def submit_reinspection(
    issue_id: uuid.UUID,
    payload: ReinspectionSubmit,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="issue_id",
            resource_type="issue",
            label="Issue",
            permission="quality.issue.reinspect",
            resolve=row_project_id(ProjectIssue),
        ),
    ),
) -> IssueOut:
    return service.submit_reinspection(
        access.session,
        access.principal.tenant_id,
        issue_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
        allow_self_review="quality.issue.accept" in access.principal.permissions,
    )


@router.get(
    "/issues/{issue_id}/reinspections",
    response_model=list[IssueReinspectionOut],
)
def list_reinspections(
    issue_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="issue_id",
            resource_type="issue",
            label="Issue",
            permission="project.issue.read",
            resolve=row_project_id(ProjectIssue),
        ),
    ),
) -> list[IssueReinspectionOut]:
    return service.list_reinspections(
        access.session, access.principal.tenant_id, issue_id
    )


@router.post("/issues/{issue_id}/accept", response_model=IssueOut)
def accept_and_close(
    issue_id: uuid.UUID,
    payload: IssueAcceptRequest,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="issue_id",
            resource_type="issue",
            label="Issue",
            permission="quality.issue.accept",
            resolve=row_project_id(ProjectIssue),
        ),
    ),
) -> IssueOut:
    return service.accept_and_close(
        access.session,
        access.principal.tenant_id,
        issue_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/issues/{issue_id}/reopen", response_model=IssueOut)
def reopen_issue(
    issue_id: uuid.UUID,
    payload: IssueReopenRequest,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="issue_id",
            resource_type="issue",
            label="Issue",
            permission="quality.issue.reopen",
            resolve=row_project_id(ProjectIssue),
        ),
    ),
) -> IssueOut:
    return service.reopen_issue(
        access.session,
        access.principal.tenant_id,
        issue_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
