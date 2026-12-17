"""Project four-quadrant business summary (workbench extension)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.modules.cost import quadrants


def project_business_summary(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, *, date_from: date | None = None, date_to: date | None = None
) -> dict[str, Any]:
    data = quadrants.four_quadrants(session, tenant_id, project_id, date_from=date_from, date_to=date_to, group_by="category")
    risks: list[dict[str, str]] = []
    if data["commitment_over_budget"]:
        risks.append({"code": "commitment_over_budget", "message": "有效承诺超过目标成本"})
    if data["actual_over_budget"]:
        risks.append({"code": "actual_over_budget", "message": "实际发生成本超过目标成本"})
    if float(data["unpaid_amount"]) > 0:
        risks.append({"code": "unpaid_payables", "message": "存在未支付应付款"})
    data["risks"] = risks
    return data
