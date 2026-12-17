from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class PartnerCreate(BaseModel):
    partner_no: Annotated[str, Field(min_length=1, max_length=64)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    partner_category: Literal["supplier", "subcontractor", "labor", "other"]
    credit_code: Annotated[str | None, Field(max_length=32)] = None
    contact_name: Annotated[str | None, Field(max_length=100)] = None
    contact_phone: Annotated[str | None, Field(max_length=50)] = None
    address: Annotated[str | None, Field(max_length=500)] = None
    remark: Annotated[str | None, Field(max_length=1000)] = None


class PartnerUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    partner_category: Literal["supplier", "subcontractor", "labor", "other"] | None = None
    credit_code: Annotated[str | None, Field(max_length=32)] = None
    contact_name: Annotated[str | None, Field(max_length=100)] = None
    contact_phone: Annotated[str | None, Field(max_length=50)] = None
    address: Annotated[str | None, Field(max_length=500)] = None
    status: Literal["active", "disabled"] | None = None
    remark: Annotated[str | None, Field(max_length=1000)] = None


class PartnerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    partner_no: str
    name: str
    partner_category: str
    credit_code: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    address: str | None = None
    status: str
    remark: str | None = None
    created_at: datetime
    updated_at: datetime
