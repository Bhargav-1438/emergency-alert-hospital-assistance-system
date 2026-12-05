"""Pydantic v2 schemas for patient profiles, contacts, locations, and device telemetry."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator

VALID_BLOOD_GROUPS = {"A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"}


class PatientProfileResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    email: str
    phone: str
    date_of_birth: date | None = None
    blood_group: str | None = None
    allergies: str | None = None
    medical_conditions: str | None = None
    home_address: str | None = None
    home_lat: float | None = None
    home_lng: float | None = None


class PatientProfileUpdateRequest(BaseModel):
    date_of_birth: date | None = None
    blood_group: str | None = Field(default=None, max_length=10)
    allergies: str | None = Field(default=None, max_length=2000)
    medical_conditions: str | None = Field(default=None, max_length=2000)
    home_address: str | None = Field(default=None, max_length=1000)
    home_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    home_lng: float | None = Field(default=None, ge=-180.0, le=180.0)

    @field_validator("blood_group")
    @classmethod
    def validate_blood_group(cls, v: str | None) -> str | None:
        if v is not None and v not in VALID_BLOOD_GROUPS:
            raise ValueError(f"blood_group must be one of {sorted(VALID_BLOOD_GROUPS)}")
        return v


class EmergencyContactCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    relationship: str = Field(min_length=2, max_length=60)
    phone: str = Field(min_length=7, max_length=30)
    telegram_chat_id: str | None = Field(default=None, max_length=64)
    priority_order: int = Field(default=1, ge=1, le=20)


class EmergencyContactResponse(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    name: str
    relationship: str
    phone: str
    telegram_chat_id: str | None = None
    priority_order: int


class PatientLocationRequest(BaseModel):
    lat: float = Field(ge=-90.0, le=90.0)
    lng: float = Field(ge=-180.0, le=180.0)
    accuracy_m: float | None = Field(default=None, ge=0.0)
    recorded_at: datetime | None = None


class PatientLocationResponse(BaseModel):
    id: int
    recorded_at: datetime


class DeviceRegisterRequest(BaseModel):
    device_uid: str = Field(min_length=3, max_length=64)
    firmware_version: str = Field(default="sim-0.1", max_length=32)


class DeviceRegisterResponse(BaseModel):
    device_id: uuid.UUID
    device_uid: str
    device_api_key: str
    firmware_version: str


class DeviceSummaryResponse(BaseModel):
    id: uuid.UUID
    device_uid: str
    firmware_version: str
    battery_pct: int | None = None
    last_seen_at: datetime | None = None
    is_active: bool


class DeviceTelemetryRequest(BaseModel):
    recorded_at: datetime
    accel_magnitude_g: float | None = Field(default=None, ge=0.0)
    is_immobile: bool | None = None
    heart_rate_bpm: int | None = Field(default=None, ge=25, le=250)
    spo2_pct: float | None = Field(default=None, ge=50.0, le=100.0)
    vitals_is_simulated: bool = True
    gps_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    gps_lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    battery_pct: int | None = Field(default=None, ge=0, le=100)


class DeviceTelemetryResponse(BaseModel):
    status: str = "RECORDED"
    device_uid: str
    vitals_is_simulated: bool
