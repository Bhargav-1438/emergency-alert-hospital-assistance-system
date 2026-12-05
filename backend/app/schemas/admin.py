"""Pydantic v2 schemas for admin overview endpoints."""

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models.enums import AmbulanceStatus


class AdminHospitalSummary(BaseModel):
    id: uuid.UUID
    name: str
    address: str
    phone: str
    lat: float
    lng: float
    is_accepting_cases: bool
    available_er_beds: int
    is_simulated: bool


class AdminAmbulanceSummary(BaseModel):
    id: uuid.UUID
    hospital_id: uuid.UUID | None = None
    driver_user_id: uuid.UUID | None = None
    vehicle_number: str
    status: AmbulanceStatus
    current_lat: float | None = None
    current_lng: float | None = None
    last_location_at: datetime | None = None
    is_simulated: bool
