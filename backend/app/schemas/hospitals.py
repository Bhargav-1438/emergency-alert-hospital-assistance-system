"""Pydantic v2 schemas for hospital triage alerts, acceptance, and decline."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import AmbulanceStatus, CaseStatus, LocationSource, TriggerType


class PatientTriageSummary(BaseModel):
    id: uuid.UUID
    full_name: str
    phone: str
    blood_group: str | None = None
    allergies: str | None = None
    medical_conditions: str | None = None


class AmbulanceDispatchSummary(BaseModel):
    id: uuid.UUID
    vehicle_number: str
    status: AmbulanceStatus
    is_simulated: bool


class VitalsSnapshot(BaseModel):
    heart_rate_bpm: int | None = None
    spo2_pct: float | None = None
    is_simulated: bool = True


class HospitalAlertSummary(BaseModel):
    case_id: uuid.UUID
    case_code: str
    status: CaseStatus
    trigger_type: TriggerType
    location_source: LocationSource
    incident_lat: float
    incident_lng: float
    hospital_notified_at: datetime | None = None
    escalation_count: int
    notes: str | None = None
    patient: PatientTriageSummary
    vitals: VitalsSnapshot | None = None
    hospital_is_simulated: bool


class HospitalAcceptResponse(BaseModel):
    case_id: uuid.UUID
    case_code: str
    status: CaseStatus
    ambulance: AmbulanceDispatchSummary | None = None
    dispatch_warning: str | None = None
    estimated_arrival_at: datetime | None = None


class HospitalDeclineRequest(BaseModel):
    reason: str = Field(min_length=2, max_length=500)


class HospitalDeclineResponse(BaseModel):
    case_id: uuid.UUID
    case_code: str
    status: CaseStatus
    escalated_to_hospital_id: uuid.UUID | None = None
    escalated_to_hospital_name: str | None = None
