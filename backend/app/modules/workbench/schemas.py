"""Enterprise business workbench schemas."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class RiskItem(BaseModel):
    risk_type: str
    level: str
    project_id: uuid.UUID
    project_name: str
    message: str
    contract_id: uuid.UUID | None = None


class ProjectOperatingOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    status: str
    project_manager_id: uuid.UUID | None = None
    project_manager_name: str | None = None
    contract_original_amount: Decimal
    contract_change_amount: Decimal
    current_contract_amount: Decimal
    planned_receipt_amount: Decimal
    received_amount: Decimal
    outstanding_amount: Decimal
    confirmed_cost: Decimal
    unconfirmed_cost: Decimal
    registered_gross_margin: Decimal
    risk_status: str
    risk_count: int
    currency: str = "CNY"
    budget_amount: Decimal | None = None
    commitment_amount: Decimal | None = None
    actual_amount: Decimal | None = None
    paid_amount: Decimal | None = None
    unpaid_amount: Decimal | None = None
    open_commitment_amount: Decimal | None = None
    eac: Decimal | None = None
    forecast_gross_margin: Decimal | None = None
    cost_risk: bool = False


class EnterpriseOverviewOut(BaseModel):
    total_projects: int
    active_projects: int
    completed_projects: int
    suspended_projects: int
    contract_original_amount: Decimal
    contract_change_amount: Decimal
    contract_current_amount: Decimal
    planned_receipt_amount: Decimal
    received_amount: Decimal
    outstanding_amount: Decimal
    confirmed_cost_amount: Decimal
    unconfirmed_cost_amount: Decimal
    registered_gross_margin: Decimal
    risk_count: int
    scope: str
    date_from: date | None = None
    date_to: date | None = None
    project_id: uuid.UUID | None = None
    currency: str = "CNY"
    metric_note: str = "登记口径毛利=当前合同金额-累计确认成本，不等同于财务会计利润"
    budget_amount: Decimal | None = None
    commitment_amount: Decimal | None = None
    open_commitment_amount: Decimal | None = None
    actual_amount: Decimal | None = None
    paid_amount: Decimal | None = None
    unpaid_amount: Decimal | None = None
    eac: Decimal | None = None
    forecast_gross_margin: Decimal | None = None
    cost_risk_project_count: int | None = None
    high_risk_project_count: int | None = None
    forecast_metric_note: str = "预计毛利为经营预测口径（承诺法），不等同于法定会计利润"


class EnterpriseWorkbenchOut(BaseModel):
    overview: EnterpriseOverviewOut
    projects: list[ProjectOperatingOut]
    risks: list[RiskItem]


class ProjectBusinessOut(BaseModel):
    project_id: uuid.UUID
    project_name: str
    current_contract_amount: Decimal
    contract_change_amount: Decimal
    planned_receipt_amount: Decimal
    received_amount: Decimal
    outstanding_amount: Decimal
    confirmed_cost: Decimal
    unconfirmed_cost: Decimal
    registered_gross_margin: Decimal
    risk_count: int
    currency: str = "CNY"
    metric_note: str = "登记口径毛利=当前合同金额-累计确认成本，不等同于财务会计利润"
