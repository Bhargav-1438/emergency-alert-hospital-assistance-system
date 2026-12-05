"""Emergency alert ingestion endpoints (/api/v1/alerts)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.database import get_db
from app.core.security import hash_device_api_key
from app.models import Device, Patient, User, UserRole
from app.schemas.alerts import AlertAckResponse, DeviceAlertRequest, ManualSosRequest
from app.services.alert_engine import ingest_device_alert, ingest_manual_sos

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.post("/device", response_model=AlertAckResponse, status_code=status.HTTP_201_CREATED)
async def submit_device_alert(
    payload: DeviceAlertRequest,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    x_device_key: Annotated[str | None, Header(alias="X-Device-Key")] = None,
) -> AlertAckResponse:
    """Ingest a wristband emergency alert with X-Device-Key auth and event_id deduplication."""
    if not x_device_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Device-Key header.",
        )

    key_hash = hash_device_api_key(x_device_key)
    dev_res = await db.execute(
        select(Device).where(
            Device.device_uid == payload.device_uid,
            Device.api_key_hash == key_hash,
            Device.is_active.is_(True),
        )
    )
    device = dev_res.scalar_one_or_none()
    if device is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid device credentials.",
        )

    ack, created = await ingest_device_alert(db, device, payload)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return ack


@router.post("/sos", response_model=AlertAckResponse, status_code=status.HTTP_201_CREATED)
async def submit_manual_sos(
    payload: ManualSosRequest,
    response: Response,
    current_user: Annotated[User, Depends(require_roles(UserRole.PATIENT))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AlertAckResponse:
    """Ingest a manual SOS alert from the Patient & Family PWA."""
    pat_res = await db.execute(select(Patient).where(Patient.user_id == current_user.id))
    patient = pat_res.scalar_one_or_none()
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient profile not found.",
        )

    ack, created = await ingest_manual_sos(db, current_user, patient, payload)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return ack
