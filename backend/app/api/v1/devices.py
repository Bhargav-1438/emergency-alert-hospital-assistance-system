"""Device registration, telemetry, and status synchronization endpoints (/api/v1/devices)."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_authenticated_device, require_roles
from app.core.database import get_db
from app.core.security import generate_device_api_key
from app.models import Case, CaseStatus, Device, DeviceTelemetry, Hospital, Patient, User, UserRole
from app.schemas.alerts import (
    AlertAckResponse,
    DeviceActiveCaseResponse,
    DeviceAlertRequest,
    SimulatedDeviceAlertRequest,
)
from app.schemas.patients import (
    DeviceRegisterRequest,
    DeviceRegisterResponse,
    DeviceSummaryResponse,
    DeviceTelemetryRequest,
    DeviceTelemetryResponse,
)
from app.services.alert_engine import ingest_device_alert
from app.services.dispatch_engine import make_wkt_point

router = APIRouter(prefix="/devices", tags=["devices"])

TERMINAL_STATUSES = {CaseStatus.CLOSED, CaseStatus.FALSE_ALARM}


@router.get("/me", response_model=list[DeviceSummaryResponse])
async def list_my_devices(
    current_user: Annotated[User, Depends(require_roles(UserRole.PATIENT))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[DeviceSummaryResponse]:
    """List wristbands registered to the authenticated patient."""
    patient_id = (
        await db.execute(select(Patient.id).where(Patient.user_id == current_user.id))
    ).scalar_one_or_none()
    if patient_id is None:
        return []

    rows = (
        (
            await db.execute(
                select(Device).where(Device.patient_id == patient_id).order_by(Device.device_uid)
            )
        )
        .scalars()
        .all()
    )
    return [
        DeviceSummaryResponse(
            id=d.id,
            device_uid=d.device_uid,
            firmware_version=d.firmware_version,
            battery_pct=d.battery_pct,
            last_seen_at=d.last_seen_at,
            is_active=d.is_active,
        )
        for d in rows
    ]


@router.post("/register", response_model=DeviceRegisterResponse, status_code=status.HTTP_201_CREATED)
async def register_device(
    payload: DeviceRegisterRequest,
    current_user: Annotated[User, Depends(require_roles(UserRole.PATIENT, UserRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DeviceRegisterResponse:
    """Register a wristband/simulator and return a one-time X-Device-Key."""
    existing = await db.execute(select(Device).where(Device.device_uid == payload.device_uid))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A device with this device_uid is already registered.",
        )

    patient_id = None
    if current_user.role == UserRole.PATIENT:
        patient_id = (
            await db.execute(select(Patient.id).where(Patient.user_id == current_user.id))
        ).scalar_one_or_none()

    raw_key, key_hash = generate_device_api_key()
    device = Device(
        device_uid=payload.device_uid,
        api_key_hash=key_hash,
        patient_id=patient_id,
        firmware_version=payload.firmware_version,
        is_active=True,
    )
    db.add(device)
    await db.commit()
    await db.refresh(device)
    return DeviceRegisterResponse(
        device_id=device.id,
        device_uid=device.device_uid,
        device_api_key=raw_key,
        firmware_version=device.firmware_version,
    )


@router.post(
    "/{device_uid}/telemetry",
    response_model=DeviceTelemetryResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def submit_device_telemetry(
    payload: DeviceTelemetryRequest,
    device: Annotated[Device, Depends(get_authenticated_device)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DeviceTelemetryResponse:
    """Record device telemetry with explicit vitals_is_simulated labelling."""
    location = (
        make_wkt_point(payload.gps_lat, payload.gps_lng)
        if payload.gps_lat is not None and payload.gps_lng is not None
        else None
    )
    row = DeviceTelemetry(
        device_id=device.id,
        recorded_at=payload.recorded_at,
        accel_magnitude_g=payload.accel_magnitude_g,
        is_immobile=payload.is_immobile,
        heart_rate_bpm=payload.heart_rate_bpm,
        spo2_pct=payload.spo2_pct,
        vitals_is_simulated=payload.vitals_is_simulated,
        location=location,
        battery_pct=payload.battery_pct,
    )
    db.add(row)
    device.last_seen_at = datetime.now(UTC)
    if payload.battery_pct is not None:
        device.battery_pct = payload.battery_pct
    await db.commit()
    return DeviceTelemetryResponse(
        status="RECORDED",
        device_uid=device.device_uid,
        vitals_is_simulated=payload.vitals_is_simulated,
    )


@router.get("/{device_uid}/active-case", response_model=DeviceActiveCaseResponse)
async def get_device_active_case(
    device: Annotated[Device, Depends(get_authenticated_device)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DeviceActiveCaseResponse:
    """Allow a wristband to poll subsequent case lifecycle status after alert ack."""
    if device.patient_id is None:
        return DeviceActiveCaseResponse(has_active_case=False)

    res = await db.execute(
        select(Case)
        .where(
            Case.patient_id == device.patient_id,
            Case.status.not_in(TERMINAL_STATUSES),
        )
        .order_by(desc(Case.created_at))
        .limit(1)
    )
    case = res.scalar_one_or_none()
    if case is None:
        return DeviceActiveCaseResponse(has_active_case=False)

    hospital_name = None
    hospital_is_simulated = None
    if case.hospital_id is not None:
        hosp_res = await db.execute(select(Hospital).where(Hospital.id == case.hospital_id))
        hospital = hosp_res.scalar_one_or_none()
        if hospital is not None:
            hospital_name = hospital.name
            hospital_is_simulated = hospital.is_simulated

    return DeviceActiveCaseResponse(
        has_active_case=True,
        case_id=case.id,
        case_code=case.case_code,
        status=case.status,
        hospital_name=hospital_name,
        hospital_is_simulated=hospital_is_simulated,
        estimated_arrival_at=case.estimated_arrival_at,
    )


async def _get_owned_active_device(
    device_uid: str,
    current_user: User,
    db: AsyncSession,
) -> Device:
    patient_id = (
        await db.execute(select(Patient.id).where(Patient.user_id == current_user.id))
    ).scalar_one_or_none()
    if patient_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient profile not found.",
        )

    dev_res = await db.execute(
        select(Device).where(
            Device.device_uid == device_uid,
            Device.patient_id == patient_id,
            Device.is_active.is_(True),
        )
    )
    device = dev_res.scalar_one_or_none()
    if device is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active wristband not found for this patient.",
        )
    return device


@router.post(
    "/{device_uid}/simulate-telemetry",
    response_model=DeviceTelemetryResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def simulate_device_telemetry(
    device_uid: str,
    payload: DeviceTelemetryRequest,
    current_user: Annotated[User, Depends(require_roles(UserRole.PATIENT))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DeviceTelemetryResponse:
    """Patient-authenticated backend-mediated telemetry simulation (no X-Device-Key in browser)."""
    device = await _get_owned_active_device(device_uid, current_user, db)
    location = (
        make_wkt_point(payload.gps_lat, payload.gps_lng)
        if payload.gps_lat is not None and payload.gps_lng is not None
        else None
    )
    row = DeviceTelemetry(
        device_id=device.id,
        recorded_at=payload.recorded_at,
        accel_magnitude_g=payload.accel_magnitude_g,
        is_immobile=payload.is_immobile,
        heart_rate_bpm=payload.heart_rate_bpm,
        spo2_pct=payload.spo2_pct,
        vitals_is_simulated=True,
        location=location,
        battery_pct=payload.battery_pct,
    )
    db.add(row)
    device.last_seen_at = datetime.now(UTC)
    if payload.battery_pct is not None:
        device.battery_pct = payload.battery_pct
    await db.commit()
    return DeviceTelemetryResponse(
        status="RECORDED",
        device_uid=device.device_uid,
        vitals_is_simulated=True,
    )


@router.post(
    "/{device_uid}/simulate-alert",
    response_model=AlertAckResponse,
    status_code=status.HTTP_201_CREATED,
)
async def simulate_device_alert(
    device_uid: str,
    payload: SimulatedDeviceAlertRequest,
    response: Response,
    current_user: Annotated[User, Depends(require_roles(UserRole.PATIENT))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AlertAckResponse:
    """Patient-authenticated backend-mediated wristband alert using the real ingest_device_alert contract."""
    device = await _get_owned_active_device(device_uid, current_user, db)
    device_payload = DeviceAlertRequest(
        event_id=payload.event_id,
        device_uid=device.device_uid,
        triggered_at=payload.triggered_at,
        impact_g=payload.impact_g,
        immobility_seconds=payload.immobility_seconds,
        heart_rate_bpm=payload.heart_rate_bpm,
        spo2_pct=payload.spo2_pct,
        vitals_is_simulated=True,
        gps_lat=payload.gps_lat,
        gps_lng=payload.gps_lng,
    )
    ack, created = await ingest_device_alert(db, device, device_payload)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return ack
