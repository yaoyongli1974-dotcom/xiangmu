"""Project repository."""

from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.modules.identity.models import User
from app.modules.project.models import Project, ProjectMembership, ProjectStatusHistory
from app.modules.tenancy.models import MembershipRole, Role


def list_projects(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    status: str | None = None,
    query: str | None = None,
    offset: int = 0,
    limit: int = 20,
) -> tuple[list[Project], int]:
    conditions = [Project.tenant_id == tenant_id, Project.deleted_at.is_(None)]
    if status:
        conditions.append(Project.status == status)
    if query:
        needle = f"%{query.strip()}%"
        conditions.append(or_(Project.name.ilike(needle), Project.code.ilike(needle)))
    total = session.execute(
        select(func.count()).select_from(Project).where(*conditions)
    ).scalar_one()
    rows = list(
        session.execute(
            select(Project)
            .where(*conditions)
            .order_by(Project.created_at.desc())
            .offset(offset)
            .limit(limit)
        ).scalars()
    )
    return rows, total


def get_project(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> Project | None:
    return session.execute(
        select(Project).where(
            Project.id == project_id,
            Project.tenant_id == tenant_id,
            Project.deleted_at.is_(None),
        )
    ).scalar_one_or_none()


def get_membership(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, user_id: uuid.UUID
) -> ProjectMembership | None:
    return session.execute(
        select(ProjectMembership).where(
            ProjectMembership.tenant_id == tenant_id,
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == user_id,
        )
    ).scalar_one_or_none()


def list_members(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, *, include_removed: bool = False
) -> list[tuple[ProjectMembership, User]]:
    conditions = [
        ProjectMembership.tenant_id == tenant_id,
        ProjectMembership.project_id == project_id,
    ]
    if not include_removed:
        conditions.append(ProjectMembership.status == "active")
        conditions.append(ProjectMembership.deleted_at.is_(None))
    rows = session.execute(
        select(ProjectMembership, User)
        .join(User, User.id == ProjectMembership.user_id)
        .where(*conditions)
        .order_by(ProjectMembership.created_at)
    ).all()
    return [(row[0], row[1]) for row in rows]


def roles_for_project_memberships(
    session: Session, membership_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[str]]:
    if not membership_ids:
        return {}
    rows = session.execute(
        select(MembershipRole.project_membership_id, Role.code)
        .join(Role, Role.id == MembershipRole.role_id)
        .where(MembershipRole.project_membership_id.in_(membership_ids))
    ).all()
    result: dict[uuid.UUID, list[str]] = {}
    for membership_id, code in rows:
        result.setdefault(membership_id, []).append(code)
    return {key: sorted(value) for key, value in result.items()}


def list_status_history(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> list[ProjectStatusHistory]:
    return list(
        session.execute(
            select(ProjectStatusHistory)
            .where(
                ProjectStatusHistory.tenant_id == tenant_id,
                ProjectStatusHistory.project_id == project_id,
            )
            .order_by(ProjectStatusHistory.created_at)
        ).scalars()
    )
