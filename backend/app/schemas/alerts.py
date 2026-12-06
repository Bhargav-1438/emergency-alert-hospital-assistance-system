"""Pydantic v2 schemas for emergency alerts and device status sync."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import CaseStatus, LocationSource, TriggerType


class DeviceAlertRequest(BaseModel):
    event_id: str = Field(min_length=1, max_length=128)
    device_uid: str = Field(min_length=1, max_length=64)
    triggered_at: datetime
    impact_g: float = Field(ge=0.0)
    immobility_seconds: int = Field(default=0, ge=0)
    heart_rate_bpm: int | None = Field(default=None, ge=25, le=250)
    spo2_pct: float | None = Field(default=None, ge=50.0, le=100.0)
    vitals_is_simulated: bool = True
    gps_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    gps_lng: float | None = Field(default=None, ge=-180.0, le=180.0)


class SimulatedDeviceAlertRequest(BaseModel):
    event_id: str = Field(min_length=1, max_length=128)
    triggered_at: datetime
    impact_g: float = Field(ge=0.0)
    immobility_seconds: int = Field(default=0, ge=0)
    heart_rate_bpm: int | None = Field(default=None, ge=25, le=250)
    spo2_pct: float | None = Field(default=None, ge=50.0, le=100.0)
    gps_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    gps_lng: float | None = Field(default=None, ge=-180.0, le=180.0)


class ManualSosRequest(BaseModel):
    event_id: str = Field(min_length=1, max_length=128)
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    notes: str | None = Field(default=None, max_length=1000)


class AlertAckResponse(BaseModel):
    ack_status: str = "ACKNOWLEDGED"
    deduplicated: bool
    case_id: uuid.UUID
    case_code: str
    case_status: CaseStatus
    location_source: LocationSource
    trigger_type: TriggerType


class DeviceActiveCaseResponse(BaseModel):
    has_active_case: bool
    case_id: uuid.UUID | None = None
    case_code: str | None = None
    status: CaseStatus | None = None
    hospital_name: str | None = None
    hospital_is_simulated: bool | None = None
    estimated_arrival_at: datetime | None = None
