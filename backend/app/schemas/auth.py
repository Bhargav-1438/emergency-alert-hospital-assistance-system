"""Pydantic v2 schemas for authentication and error responses."""

import uuid
from typing import Annotated, Any

from pydantic import BaseModel, Field

from app.models.enums import UserRole

EmailField = Annotated[str, Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)]


class ErrorDetail(BaseModel):
    field: str | None = None
    issue: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail] = Field(default_factory=list)
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class RegisterRequest(BaseModel):
    email: EmailField
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=150)
    phone: str = Field(min_length=7, max_length=30)
    role: UserRole = UserRole.PATIENT


class LoginRequest(BaseModel):
    email: EmailField
    password: str = Field(min_length=1, max_length=128)


class UserSummary(BaseModel):
    id: uuid.UUID
    email: EmailField
    full_name: str
    phone: str
    role: UserRole
    hospital_id: uuid.UUID | None = None
    patient_id: uuid.UUID | None = None
    ambulance_id: uuid.UUID | None = None


class AuthResponse(BaseModel):
    user: UserSummary
    access_token: str
    token_type: str = "bearer"


class HealthResponse(BaseModel):
    status: str
    service: str
    environment: str
    simulation_mode: bool = True
    details: dict[str, Any] = Field(default_factory=dict)
