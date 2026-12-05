"""Pydantic v2 schemas for driver assignment, live GPS, and status updates."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import AmbulanceStatus, CaseStatus


class GeoPointOut(BaseModel):
    lat: float
    lng: float
    is_simulated: bool = False


class RouteInfoOut(BaseModel):
    distance_meters: float
    duration_seconds: float
    eta_at: datetime
    geometry_geojson: dict[str, Any]
    route_source: str
    is_simulated_eta: bool


class DriverAssignmentResponse(BaseModel):
    has_assignment: bool
    ambulance_id: uuid.UUID
    vehicle_number: str
    ambulance_status: AmbulanceStatus
    ambulance_is_simulated: bool
    case_id: uuid.UUID | None = None
    case_code: str | None = None
    case_status: CaseStatus | None = None
    pickup: GeoPointOut | None = None
    hospital_name: str | None = None
    hospital_location: GeoPointOut | None = None
    route: RouteInfoOut | None = None


class DriverLocationUpdateRequest(BaseModel):
    lat: float = Field(ge=-90.0, le=90.0)
    lng: float = Field(ge=-180.0, le=180.0)
    heading_deg: float | None = Field(default=None, ge=0.0, le=360.0)
    speed_kmh: float | None = Field(default=None, ge=0.0, le=250.0)
    is_simulated: bool = True


class DriverLocationUpdateResponse(BaseModel):
    ambulance_id: uuid.UUID
    lat: float
    lng: float
    is_simulated: bool
    estimated_arrival_at: datetime | None = None
    route_source: str | None = None
    is_simulated_eta: bool | None = None


class DriverCaseStatusRequest(BaseModel):
    status: CaseStatus


class DriverCaseStatusResponse(BaseModel):
    case_id: uuid.UUID
    case_code: str
    status: CaseStatus
    ambulance_status: AmbulanceStatus


class DriverAvailabilityRequest(BaseModel):
    status: AmbulanceStatus


class DriverAvailabilityResponse(BaseModel):
    ambulance_id: uuid.UUID
    vehicle_number: str
    status: AmbulanceStatus
