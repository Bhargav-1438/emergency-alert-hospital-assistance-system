"""Spatial dispatch engine for hospitals and ambulances (PostGIS)."""

import asyncio
import struct
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from geoalchemy2.elements import WKBElement, WKTElement
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import (
    ActorType,
    Ambulance,
    AmbulanceStatus,
    Case,
    CaseEvent,
    CaseStatus,
    EmergencyContact,
    Hospital,
    Patient,
    User,
)
from app.services.osrm_client import calculate_route_and_eta
from app.services.telegram_client import notify_emergency_contacts_and_hospital
from app.services.ws_manager import ws_manager


def make_wkt_point(lat: float, lng: float) -> WKTElement:
    """Construct a WGS84 WKT POINT(lng lat) element."""
    return WKTElement(f"POINT({lng} {lat})", srid=4326)


async def extract_lat_lng(_db: AsyncSession, geog_expr: Any) -> tuple[float, float]:
    """Extract (lat, lng) from a GeoAlchemy2 WKBElement or WKTElement."""
    if isinstance(geog_expr, WKBElement):
        wkb = bytes(geog_expr.data)
        endian = "<" if wkb[0] == 1 else ">"
        geom_type = struct.unpack(f"{endian}I", wkb[1:5])[0]
        offset = 9 if (geom_type & 0x20000000) else 5
        lng, lat = struct.unpack(f"{endian}dd", wkb[offset : offset + 16])
        return float(lat), float(lng)
    if isinstance(geog_expr, WKTElement):
        coords = geog_expr.desc.split("(", 1)[1].rstrip(")").strip().split()
        return float(coords[1]), float(coords[0])
    raise ValueError(f"Unsupported geometry element: {type(geog_expr)!r}")


def record_case_event(
    db: AsyncSession,
    *,
    case_id: uuid.UUID,
    from_status: CaseStatus | None,
    to_status: CaseStatus,
    actor_type: ActorType,
    actor_id: uuid.UUID | None = None,
    message: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> CaseEvent:
    """Append an immutable audit record to case_events."""
    event = CaseEvent(
        case_id=case_id,
        from_status=from_status.value if from_status is not None else None,
        to_status=to_status.value,
        actor_type=actor_type,
        actor_id=actor_id,
        message=message,
        event_metadata=metadata or {},
    )
    db.add(event)
    return event


async def find_nearest_hospital(
    db: AsyncSession,
    lat: float,
    lng: float,
    excluded_hospital_ids: list[str] | None = None,
) -> Hospital | None:
    """Select the nearest accepting hospital with available ER beds via PostGIS."""
    point = make_wkt_point(lat, lng)
    stmt = select(Hospital).where(
        Hospital.is_accepting_cases.is_(True),
        Hospital.available_er_beds > 0,
    )
    if excluded_hospital_ids:
        excluded_uuids = [uuid.UUID(hid) for hid in excluded_hospital_ids]
        stmt = stmt.where(Hospital.id.not_in(excluded_uuids))

    stmt = stmt.order_by(func.ST_Distance(Hospital.location, point)).limit(1)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def find_nearest_available_ambulance(
    db: AsyncSession,
    lat: float,
    lng: float,
) -> Ambulance | None:
    """Select and row-lock the nearest AVAILABLE ambulance via PostGIS SKIP LOCKED."""
    point = make_wkt_point(lat, lng)
    stmt = (
        select(Ambulance)
        .where(Ambulance.status == AmbulanceStatus.AVAILABLE)
        .order_by(
            Ambulance.current_location.is_(None),
            func.ST_Distance(Ambulance.current_location, point),
        )
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def build_hospital_alert_ws_payload(
    db: AsyncSession,
    case: Case,
    patient: Patient,
    patient_user: User,
    lat: float,
    lng: float,
    vitals: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the hospital.alert_created WebSocket data payload."""
    settings = get_settings()
    notified_at = case.hospital_notified_at or datetime.now(UTC)
    deadline = notified_at + timedelta(seconds=settings.HOSPITAL_ESCALATION_TIMEOUT_SECONDS)
    return {
        "case_code": case.case_code,
        "trigger_type": case.trigger_type.value,
        "patient": {
            "full_name": patient_user.full_name,
            "blood_group": patient.blood_group,
            "allergies": patient.allergies,
        },
        "incident_location": {
            "lat": lat,
            "lng": lng,
            "source": case.location_source.value,
        },
        "vitals": vitals
        or {"heart_rate_bpm": None, "spo2_pct": None, "is_simulated": True},
        "escalation_count": case.escalation_count,
        "response_deadline_at": deadline.isoformat(),
    }


async def accept_hospital_case(
    db: AsyncSession,
    case: Case,
    hospital_user: User,
) -> tuple[Case, Ambulance | None, str | None, list[tuple[list[str], str, dict[str, Any]]]]:
    """Accept a notified case and auto-dispatch the nearest AVAILABLE ambulance."""
    if case.hospital_id != hospital_user.hospital_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Case is not assigned to your hospital.",
        )
    if case.status != CaseStatus.HOSPITAL_NOTIFIED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot accept case in status '{case.status.value}'.",
        )

    ws_messages: list[tuple[list[str], str, dict[str, Any]]] = []
    case.status = CaseStatus.HOSPITAL_ACCEPTED
    record_case_event(
        db,
        case_id=case.id,
        from_status=CaseStatus.HOSPITAL_NOTIFIED,
        to_status=CaseStatus.HOSPITAL_ACCEPTED,
        actor_type=ActorType.HOSPITAL,
        actor_id=hospital_user.id,
        message="Hospital accepted emergency case.",
        metadata={"hospital_id": str(hospital_user.hospital_id)},
    )
    ws_messages.append(
        (
            [f"patient:{case.patient_id}", f"hospital:{case.hospital_id}", "admin:all"],
            "case.status_changed",
            {
                "case_code": case.case_code,
                "from_status": CaseStatus.HOSPITAL_NOTIFIED.value,
                "to_status": CaseStatus.HOSPITAL_ACCEPTED.value,
                "actor_type": ActorType.HOSPITAL.value,
                "estimated_arrival_at": None,
            },
        )
    )

    lat, lng = await extract_lat_lng(db, case.incident_location)
    ambulance = await find_nearest_available_ambulance(db, lat, lng)
    dispatch_warning: str | None = None

    if ambulance is not None:
        hosp_res = await db.execute(select(Hospital).where(Hospital.id == case.hospital_id))
        hospital = hosp_res.scalar_one()
        h_lat, h_lng = await extract_lat_lng(db, hospital.location)

        if ambulance.current_location is not None:
            a_lat, a_lng = await extract_lat_lng(db, ambulance.current_location)
        else:
            a_lat, a_lng = h_lat, h_lng

        route_res = await calculate_route_and_eta(a_lat, a_lng, lat, lng)
        eta = route_res.eta_at

        ambulance.status = AmbulanceStatus.DISPATCHED
        case.ambulance_id = ambulance.id
        case.status = CaseStatus.AMBULANCE_ASSIGNED
        case.estimated_arrival_at = eta

        record_case_event(
            db,
            case_id=case.id,
            from_status=CaseStatus.HOSPITAL_ACCEPTED,
            to_status=CaseStatus.AMBULANCE_ASSIGNED,
            actor_type=ActorType.DISPATCH_ENGINE,
            actor_id=None,
            message=f"Assigned nearest available ambulance {ambulance.vehicle_number}.",
            metadata={
                "ambulance_id": str(ambulance.id),
                "vehicle_number": ambulance.vehicle_number,
                "is_simulated": ambulance.is_simulated,
                "route_source": route_res.route_source,
                "is_simulated_eta": route_res.is_simulated_eta,
                "distance_meters": route_res.distance_meters,
            },
        )

        if ambulance.driver_user_id is not None:
            ws_messages.append(
                (
                    [f"driver:{ambulance.driver_user_id}"],
                    "driver.dispatch_assigned",
                    {
                        "case_code": case.case_code,
                        "ambulance_id": str(ambulance.id),
                        "is_simulated": ambulance.is_simulated,
                        "pickup": {"lat": lat, "lng": lng},
                        "hospital": {
                            "id": str(hospital.id),
                            "name": hospital.name,
                            "lat": h_lat,
                            "lng": h_lng,
                            "is_simulated": hospital.is_simulated,
                        },
                        "estimated_arrival_at": eta.isoformat(),
                    },
                )
            )

        rooms = [f"patient:{case.patient_id}", f"hospital:{case.hospital_id}", "admin:all"]
        if ambulance.driver_user_id is not None:
            rooms.append(f"driver:{ambulance.driver_user_id}")
        ws_messages.append(
            (
                rooms,
                "case.status_changed",
                {
                    "case_code": case.case_code,
                    "from_status": CaseStatus.HOSPITAL_ACCEPTED.value,
                    "to_status": CaseStatus.AMBULANCE_ASSIGNED.value,
                    "actor_type": ActorType.DISPATCH_ENGINE.value,
                    "estimated_arrival_at": eta.isoformat(),
                },
            )
        )
    else:
        dispatch_warning = "No available ambulance found in dispatch pool; escalated for manual dispatch."
        record_case_event(
            db,
            case_id=case.id,
            from_status=CaseStatus.HOSPITAL_ACCEPTED,
            to_status=CaseStatus.HOSPITAL_ACCEPTED,
            actor_type=ActorType.DISPATCH_ENGINE,
            actor_id=None,
            message=dispatch_warning,
            metadata={"requires_manual_escalation": True},
        )
        ws_messages.append(
            (
                [f"hospital:{case.hospital_id}", "admin:all"],
                "dispatch.ambulance_unavailable",
                {
                    "case_code": case.case_code,
                    "hospital_id": str(case.hospital_id),
                    "reason": "No available ambulance found in dispatch pool",
                    "requires_manual_escalation": True,
                },
            )
        )

    # Fetch contact chat IDs and hospital/patient names before commit for non-blocking Telegram
    pat_res = await db.execute(select(Patient).where(Patient.id == case.patient_id))
    patient = pat_res.scalar_one()
    pat_user = (await db.execute(select(User).where(User.id == patient.user_id))).scalar_one()
    hosp_obj = (await db.execute(select(Hospital).where(Hospital.id == case.hospital_id))).scalar_one()
    contact_chat_ids = [
        cid
        for cid in (
            await db.execute(
                select(EmergencyContact.telegram_chat_id).where(
                    EmergencyContact.patient_id == patient.id,
                    EmergencyContact.telegram_chat_id.is_not(None),
                )
            )
        )
        .scalars()
        .all()
        if cid
    ]

    await db.commit()
    await db.refresh(case)

    for rooms, event_name, data in ws_messages:
        await ws_manager.broadcast_to_rooms(rooms, event_name, case.id, data)

    asyncio.create_task(
        notify_emergency_contacts_and_hospital(
            case_code=case.case_code,
            patient_name=pat_user.full_name,
            hospital_name=hosp_obj.name,
            incident_lat=lat,
            incident_lng=lng,
            contact_chat_ids=contact_chat_ids,
            is_simulated_hospital=hosp_obj.is_simulated,
        )
    )

    return case, ambulance, dispatch_warning, ws_messages


async def escalate_or_decline_case(
    db: AsyncSession,
    case: Case,
    *,
    actor_type: ActorType,
    actor_id: uuid.UUID | None,
    reason: str,
    is_timeout: bool,
) -> tuple[Case, Hospital | None, list[tuple[list[str], str, dict[str, Any]]]]:
    """Reject current hospital and escalate to the next nearest eligible hospital."""
    ws_messages: list[tuple[list[str], str, dict[str, Any]]] = []
    previous_hospital_id = case.hospital_id

    rejected = list(case.rejected_hospital_ids or [])
    if previous_hospital_id is not None:
        prev_str = str(previous_hospital_id)
        if prev_str not in rejected:
            rejected.append(prev_str)
        ws_messages.append(
            (
                [f"hospital:{prev_str}"],
                "hospital.alert_escalated",
                {"case_code": case.case_code, "reason": reason},
            )
        )

    case.rejected_hospital_ids = rejected
    if is_timeout:
        case.escalation_count += 1

    lat, lng = await extract_lat_lng(db, case.incident_location)
    next_hospital = await find_nearest_hospital(db, lat, lng, excluded_hospital_ids=rejected)

    if next_hospital is not None:
        case.hospital_id = next_hospital.id
        case.hospital_notified_at = datetime.now(UTC)
        case.status = CaseStatus.HOSPITAL_NOTIFIED
        record_case_event(
            db,
            case_id=case.id,
            from_status=CaseStatus.HOSPITAL_NOTIFIED,
            to_status=CaseStatus.HOSPITAL_NOTIFIED,
            actor_type=actor_type,
            actor_id=actor_id,
            message=f"Escalated from hospital {previous_hospital_id} to {next_hospital.name}: {reason}",
            metadata={
                "previous_hospital_id": str(previous_hospital_id) if previous_hospital_id else None,
                "next_hospital_id": str(next_hospital.id),
                "escalation_count": case.escalation_count,
                "is_simulated": next_hospital.is_simulated,
            },
        )

        pat_res = await db.execute(select(Patient).where(Patient.id == case.patient_id))
        patient = pat_res.scalar_one()
        usr_res = await db.execute(select(User).where(User.id == patient.user_id))
        patient_user = usr_res.scalar_one()

        alert_data = await build_hospital_alert_ws_payload(
            db, case, patient, patient_user, lat, lng
        )
        ws_messages.append(([f"hospital:{next_hospital.id}"], "hospital.alert_created", alert_data))
        ws_messages.append(
            (
                [f"patient:{case.patient_id}", f"hospital:{next_hospital.id}", "admin:all"],
                "case.status_changed",
                {
                    "case_code": case.case_code,
                    "from_status": CaseStatus.HOSPITAL_NOTIFIED.value,
                    "to_status": CaseStatus.HOSPITAL_NOTIFIED.value,
                    "actor_type": actor_type.value,
                    "estimated_arrival_at": None,
                },
            )
        )
    else:
        case.hospital_id = None
        case.hospital_notified_at = None
        case.status = CaseStatus.ALERT_RECEIVED
        record_case_event(
            db,
            case_id=case.id,
            from_status=CaseStatus.HOSPITAL_NOTIFIED,
            to_status=CaseStatus.ALERT_RECEIVED,
            actor_type=actor_type,
            actor_id=actor_id,
            message=f"All eligible hospitals declined or timed out ({reason}); awaiting manual intervention.",
            metadata={
                "previous_hospital_id": str(previous_hospital_id) if previous_hospital_id else None,
                "escalation_exhausted": True,
            },
        )
        ws_messages.append(
            (
                [f"patient:{case.patient_id}", "admin:all"],
                "case.status_changed",
                {
                    "case_code": case.case_code,
                    "from_status": CaseStatus.HOSPITAL_NOTIFIED.value,
                    "to_status": CaseStatus.ALERT_RECEIVED.value,
                    "actor_type": actor_type.value,
                    "estimated_arrival_at": None,
                },
            )
        )

    return case, next_hospital, ws_messages
