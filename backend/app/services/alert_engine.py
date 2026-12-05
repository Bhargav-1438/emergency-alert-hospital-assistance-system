"""Emergency alert ingestion, deduplication, and 3-tier location resolution."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    ActorType,
    Case,
    CaseStatus,
    Device,
    LocationSource,
    Patient,
    PatientLocation,
    TriggerType,
    User,
)
from app.schemas.alerts import AlertAckResponse, DeviceAlertRequest, ManualSosRequest
from app.services.dispatch_engine import (
    build_hospital_alert_ws_payload,
    extract_lat_lng,
    find_nearest_hospital,
    make_wkt_point,
    record_case_event,
)
from app.services.ws_manager import ws_manager


def _generate_case_code() -> str:
    year = datetime.now(UTC).year
    suffix = uuid.uuid4().hex[:6].upper()
    return f"CSP-{year}-{suffix}"


async def resolve_patient_location(
    db: AsyncSession,
    patient: Patient,
    primary_lat: float | None,
    primary_lng: float | None,
    primary_source: LocationSource,
) -> tuple[float, float, LocationSource]:
    """Resolve incident location using the approved 3-tier fallback priority."""
    if primary_lat is not None and primary_lng is not None:
        return primary_lat, primary_lng, primary_source

    # Priority 2: Patient PWA's last-known location
    pwa_res = await db.execute(
        select(PatientLocation)
        .where(PatientLocation.patient_id == patient.id)
        .order_by(desc(PatientLocation.recorded_at), desc(PatientLocation.id))
        .limit(1)
    )
    latest_pwa = pwa_res.scalar_one_or_none()
    if latest_pwa is not None:
        lat, lng = await extract_lat_lng(db, latest_pwa.location)
        return lat, lng, LocationSource.PWA_LAST_KNOWN

    # Priority 3: Registered home address
    if patient.home_location is not None:
        lat, lng = await extract_lat_lng(db, patient.home_location)
        return lat, lng, LocationSource.HOME_ADDRESS

    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail="Unable to resolve patient location from wristband GPS, PWA history, or home address.",
    )


async def _create_and_notify_case(
    db: AsyncSession,
    *,
    source_event_id: str,
    patient: Patient,
    patient_user: User,
    device_id: uuid.UUID | None,
    trigger_type: TriggerType,
    actor_type: ActorType,
    actor_id: uuid.UUID,
    lat: float,
    lng: float,
    location_source: LocationSource,
    vitals: dict[str, Any] | None = None,
    notes: str | None = None,
    event_metadata: dict[str, Any] | None = None,
) -> tuple[AlertAckResponse, bool]:
    """Durably persist case, select nearest hospital, commit, then emit WS events."""
    case = Case(
        case_code=_generate_case_code(),
        source_event_id=source_event_id,
        patient_id=patient.id,
        device_id=device_id,
        trigger_type=trigger_type,
        status=CaseStatus.ALERT_RECEIVED,
        incident_location=make_wkt_point(lat, lng),
        location_source=location_source,
        notes=notes,
    )
    db.add(case)
    await db.flush()

    record_case_event(
        db,
        case_id=case.id,
        from_status=None,
        to_status=CaseStatus.ALERT_RECEIVED,
        actor_type=actor_type,
        actor_id=actor_id,
        message=f"Emergency alert received ({trigger_type.value}).",
        metadata=event_metadata or {},
    )

    hospital = await find_nearest_hospital(db, lat, lng)
    ws_messages: list[tuple[list[str], str, dict[str, Any]]] = []

    if hospital is not None:
        case.hospital_id = hospital.id
        case.hospital_notified_at = datetime.now(UTC)
        case.status = CaseStatus.HOSPITAL_NOTIFIED
        record_case_event(
            db,
            case_id=case.id,
            from_status=CaseStatus.ALERT_RECEIVED,
            to_status=CaseStatus.HOSPITAL_NOTIFIED,
            actor_type=ActorType.DISPATCH_ENGINE,
            actor_id=None,
            message=f"Notified nearest eligible hospital: {hospital.name}.",
            metadata={
                "hospital_id": str(hospital.id),
                "is_simulated": hospital.is_simulated,
            },
        )
        alert_data = await build_hospital_alert_ws_payload(
            db, case, patient, patient_user, lat, lng, vitals=vitals
        )
        ws_messages.append(([f"hospital:{hospital.id}"], "hospital.alert_created", alert_data))
        ws_messages.append(
            (
                [f"patient:{patient.id}", f"hospital:{hospital.id}", "admin:all"],
                "case.status_changed",
                {
                    "case_code": case.case_code,
                    "from_status": CaseStatus.ALERT_RECEIVED.value,
                    "to_status": CaseStatus.HOSPITAL_NOTIFIED.value,
                    "actor_type": ActorType.DISPATCH_ENGINE.value,
                    "estimated_arrival_at": None,
                },
            )
        )
    else:
        record_case_event(
            db,
            case_id=case.id,
            from_status=CaseStatus.ALERT_RECEIVED,
            to_status=CaseStatus.ALERT_RECEIVED,
            actor_type=ActorType.DISPATCH_ENGINE,
            actor_id=None,
            message="No accepting hospital with available ER beds found.",
            metadata={"hospital_unavailable": True},
        )
        ws_messages.append(
            (
                [f"patient:{patient.id}", "admin:all"],
                "case.status_changed",
                {
                    "case_code": case.case_code,
                    "from_status": CaseStatus.ALERT_RECEIVED.value,
                    "to_status": CaseStatus.ALERT_RECEIVED.value,
                    "actor_type": ActorType.DISPATCH_ENGINE.value,
                    "estimated_arrival_at": None,
                },
            )
        )

    await db.commit()
    await db.refresh(case)

    for rooms, event_name, data in ws_messages:
        await ws_manager.broadcast_to_rooms(rooms, event_name, case.id, data)

    return (
        AlertAckResponse(
            ack_status="ACKNOWLEDGED",
            deduplicated=False,
            case_id=case.id,
            case_code=case.case_code,
            case_status=case.status,
            location_source=case.location_source,
            trigger_type=case.trigger_type,
        ),
        True,
    )


async def ingest_device_alert(
    db: AsyncSession,
    device: Device,
    payload: DeviceAlertRequest,
) -> tuple[AlertAckResponse, bool]:
    """Ingest a wristband alert with idempotent deduplication by source_event_id."""
    existing_res = await db.execute(
        select(Case).where(Case.source_event_id == payload.event_id)
    )
    existing = existing_res.scalar_one_or_none()
    if existing is not None:
        return (
            AlertAckResponse(
                ack_status="ACKNOWLEDGED",
                deduplicated=True,
                case_id=existing.id,
                case_code=existing.case_code,
                case_status=existing.status,
                location_source=existing.location_source,
                trigger_type=existing.trigger_type,
            ),
            False,
        )

    if device.patient_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Device is not bound to a patient profile.",
        )

    pat_res = await db.execute(select(Patient).where(Patient.id == device.patient_id))
    patient = pat_res.scalar_one_or_none()
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Linked patient profile not found.",
        )

    usr_res = await db.execute(select(User).where(User.id == patient.user_id))
    patient_user = usr_res.scalar_one()

    lat, lng, loc_source = await resolve_patient_location(
        db, patient, payload.gps_lat, payload.gps_lng, LocationSource.WRISTBAND_GPS
    )

    device.last_seen_at = datetime.now(UTC)

    vitals = {
        "heart_rate_bpm": payload.heart_rate_bpm,
        "spo2_pct": payload.spo2_pct,
        "is_simulated": payload.vitals_is_simulated,
    }
    metadata = {
        "device_uid": device.device_uid,
        "impact_g": payload.impact_g,
        "immobility_seconds": payload.immobility_seconds,
        "vitals": vitals,
    }

    try:
        return await _create_and_notify_case(
            db,
            source_event_id=payload.event_id,
            patient=patient,
            patient_user=patient_user,
            device_id=device.id,
            trigger_type=TriggerType.WRISTBAND_IMPACT,
            actor_type=ActorType.DEVICE,
            actor_id=device.id,
            lat=lat,
            lng=lng,
            location_source=loc_source,
            vitals=vitals,
            event_metadata=metadata,
        )
    except IntegrityError:
        await db.rollback()
        dup_res = await db.execute(select(Case).where(Case.source_event_id == payload.event_id))
        dup = dup_res.scalar_one()
        return (
            AlertAckResponse(
                ack_status="ACKNOWLEDGED",
                deduplicated=True,
                case_id=dup.id,
                case_code=dup.case_code,
                case_status=dup.status,
                location_source=dup.location_source,
                trigger_type=dup.trigger_type,
            ),
            False,
        )


async def ingest_manual_sos(
    db: AsyncSession,
    patient_user: User,
    patient: Patient,
    payload: ManualSosRequest,
) -> tuple[AlertAckResponse, bool]:
    """Ingest a manual SOS from the Patient & Family PWA."""
    existing_res = await db.execute(
        select(Case).where(Case.source_event_id == payload.event_id)
    )
    existing = existing_res.scalar_one_or_none()
    if existing is not None:
        return (
            AlertAckResponse(
                ack_status="ACKNOWLEDGED",
                deduplicated=True,
                case_id=existing.id,
                case_code=existing.case_code,
                case_status=existing.status,
                location_source=existing.location_source,
                trigger_type=existing.trigger_type,
            ),
            False,
        )

    lat, lng, loc_source = await resolve_patient_location(
        db, patient, payload.lat, payload.lng, LocationSource.PWA_LAST_KNOWN
    )

    try:
        return await _create_and_notify_case(
            db,
            source_event_id=payload.event_id,
            patient=patient,
            patient_user=patient_user,
            device_id=None,
            trigger_type=TriggerType.MANUAL_SOS,
            actor_type=ActorType.PATIENT,
            actor_id=patient_user.id,
            lat=lat,
            lng=lng,
            location_source=loc_source,
            notes=payload.notes,
        )
    except IntegrityError:
        await db.rollback()
        dup_res = await db.execute(select(Case).where(Case.source_event_id == payload.event_id))
        dup = dup_res.scalar_one()
        return (
            AlertAckResponse(
                ack_status="ACKNOWLEDGED",
                deduplicated=True,
                case_id=dup.id,
                case_code=dup.case_code,
                case_status=dup.status,
                location_source=dup.location_source,
                trigger_type=dup.trigger_type,
            ),
            False,
        )
