"""Authentication endpoints (/api/v1/auth)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.security import create_access_token, hash_password, verify_password
from app.models import Ambulance, Patient, User, UserRole
from app.schemas.auth import AuthResponse, LoginRequest, RegisterRequest, UserSummary

router = APIRouter(prefix="/auth", tags=["auth"])


async def _build_user_summary(db: AsyncSession, user: User) -> UserSummary:
    patient_id = None
    ambulance_id = None

    if user.role == UserRole.PATIENT:
        res = await db.execute(select(Patient.id).where(Patient.user_id == user.id))
        patient_id = res.scalar_one_or_none()
    elif user.role == UserRole.DRIVER:
        res = await db.execute(select(Ambulance.id).where(Ambulance.driver_user_id == user.id))
        ambulance_id = res.scalar_one_or_none()

    return UserSummary(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        phone=user.phone,
        role=user.role,
        hospital_id=user.hospital_id,
        patient_id=patient_id,
        ambulance_id=ambulance_id,
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register_user(
    payload: RegisterRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthResponse:
    """Register a new patient or driver account."""
    if payload.role not in (UserRole.PATIENT, UserRole.DRIVER):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public registration is only permitted for patient and driver roles.",
        )

    existing = await db.execute(select(User).where(User.email == payload.email.lower()))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        phone=payload.phone,
        role=payload.role,
    )
    db.add(user)
    await db.flush()

    if user.role == UserRole.PATIENT:
        db.add(Patient(user_id=user.id))

    await db.commit()
    await db.refresh(user)

    summary = await _build_user_summary(db, user)
    token = create_access_token(str(user.id), user.role.value)
    return AuthResponse(user=summary, access_token=token)


@router.post("/login", response_model=AuthResponse)
async def login_user(
    payload: LoginRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthResponse:
    """Authenticate with email and password and receive a JWT access token."""
    result = await db.execute(select(User).where(User.email == payload.email.lower()))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive.",
        )

    summary = await _build_user_summary(db, user)
    extra_claims = {"hospital_id": str(user.hospital_id)} if user.hospital_id else None
    token = create_access_token(str(user.id), user.role.value, extra_claims=extra_claims)
    return AuthResponse(user=summary, access_token=token)


@router.get("/me", response_model=UserSummary)
async def get_me(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserSummary:
    """Return the authenticated user's profile and linked role IDs."""
    return await _build_user_summary(db, current_user)
