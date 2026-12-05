"""Pydantic v2 schemas for case tracking, event history, status updates, and expenses."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.models.enums import (
    ActorType,
    AmbulanceStatus,
    CaseStatus,
    ExpenseCategory,
    LocationSource,
    TriggerType,
)


class CaseHospitalSummary(BaseModel):
    id: uuid.UUID
    name: str
    address: str
    phone: str
    lat: float
    lng: float
    is_simulated: bool


class CaseAmbulanceSummary(BaseModel):
    id: uuid.UUID
    vehicle_number: str
    status: AmbulanceStatus
    current_lat: float | None = None
    current_lng: float | None = None
    last_location_at: datetime | None = None
    is_simulated: bool


class CaseDetailResponse(BaseModel):
    id: uuid.UUID
    case_code: str
    status: CaseStatus
    trigger_type: TriggerType
    location_source: LocationSource
    incident_lat: float
    incident_lng: float
    hospital: CaseHospitalSummary | None = None
    ambulance: CaseAmbulanceSummary | None = None
    estimated_arrival_at: datetime | None = None
    escalation_count: int
    notes: str | None = None
    created_at: datetime
    closed_at: datetime | None = None


class CaseEventResponse(BaseModel):
    id: int
    case_id: uuid.UUID
    from_status: str | None = None
    to_status: str
    actor_type: ActorType
    actor_id: uuid.UUID | None = None
    message: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class HospitalCaseStatusUpdateRequest(BaseModel):
    status: CaseStatus
    notes: str | None = Field(default=None, max_length=2000)


class CaseExpenseCreateRequest(BaseModel):
    category: ExpenseCategory
    description: str = Field(min_length=2, max_length=255)
    amount_cents: int = Field(ge=0)
    currency: str = Field(default="INR", min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, v: str) -> str:
        code = v.strip().upper()
        if len(code) != 3 or not code.isalpha():
            raise ValueError("currency must be a 3-letter ISO-4217 code (e.g. INR)")
        return code


class CaseExpenseResponse(BaseModel):
    id: uuid.UUID
    case_id: uuid.UUID
    recorded_by_user_id: uuid.UUID
    category: ExpenseCategory
    description: str
    amount_cents: int
    currency: str
    created_at: datetime
