"""Hospital triage endpoints (/api/v1/hospitals)."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.database import get_db
from app.models import (
    ActorType,
    Ambulance,
    AmbulanceStatus,
    Case,
    CaseEvent,
    CaseStatus,
    Hospital,
    Patient,
    User,
    UserRole,
)
from app.schemas.cases import HospitalCaseStatusUpdateRequest
from app.schemas.hospitals import (
    AmbulanceDispatchSummary,
    HospitalAcceptResponse,
    HospitalAlertSummary,
    HospitalDeclineRequest,
    HospitalDeclineResponse,
    PatientTriageSummary,
    VitalsSnapshot,
)
from app.services.dispatch_engine import (
    accept_hospital_case,
    escalate_or_decline_case,
    extract_lat_lng,
    record_case_event,
)
from app.services.ws_manager import ws_manager

router = APIRouter(prefix="/hospitals", tags=["hospitals"])


@router.get("/me/alerts", response_model=list[HospitalAlertSummary])
async def get_my_hospital_alerts(
    current_user: Annotated[User, Depends(require_roles(UserRole.HOSPITAL))],
    db: Annotated[AsyncSession, Depends(get_db)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
) -> list[HospitalAlertSummary]:
    """Retrieve emergency cases notified or assigned to the authenticated hospital."""
    if current_user.hospital_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Hospital user is not linked to a hospital.",
        )

    hosp_res = await db.execute(select(Hospital).where(Hospital.id == current_user.hospital_id))
    hospital = hosp_res.scalar_one()

    stmt = (
        select(Case, Patient, User)
        .join(Patient, Case.patient_id == Patient.id)
        .join(User, Patient.user_id == User.id)
        .where(Case.hospital_id == current_user.hospital_id)
    )
    if status_filter:
        statuses = [CaseStatus(s.strip()) for s in status_filter.split(",") if s.strip()]
        if statuses:
            stmt = stmt.where(Case.status.in_(statuses))

    stmt = stmt.order_by(desc(Case.created_at))
    rows = (await db.execute(stmt)).all()

    results: list[HospitalAlertSummary] = []
    for case, patient, pat_user in rows:
        lat, lng = await extract_lat_lng(db, case.incident_location)
        evt_res = await db.execute(
            select(CaseEvent.event_metadata)
            .where(CaseEvent.case_id == case.id, CaseEvent.to_status == CaseStatus.ALERT_RECEIVED.value)
            .order_by(CaseEvent.id)
            .limit(1)
        )
        evt_meta = evt_res.scalar_one_or_none() or {}
        raw_vitals = evt_meta.get("vitals") if isinstance(evt_meta, dict) else None
        vitals = (
            VitalsSnapshot(
                heart_rate_bpm=raw_vitals.get("heart_rate_bpm"),
                spo2_pct=raw_vitals.get("spo2_pct"),
                is_simulated=bool(raw_vitals.get("is_simulated", True)),
            )
            if isinstance(raw_vitals, dict)
            else None
        )
        results.append(
            HospitalAlertSummary(
                case_id=case.id,
                case_code=case.case_code,
                status=case.status,
                trigger_type=case.trigger_type,
                location_source=case.location_source,
                incident_lat=lat,
                incident_lng=lng,
                hospital_notified_at=case.hospital_notified_at,
                escalation_count=case.escalation_count,
                notes=case.notes,
                patient=PatientTriageSummary(
                    id=patient.id,
                    full_name=pat_user.full_name,
                    phone=pat_user.phone,
                    blood_group=patient.blood_group,
                    allergies=patient.allergies,
                    medical_conditions=patient.medical_conditions,
                ),
                vitals=vitals,
                hospital_is_simulated=hospital.is_simulated,
            )
        )
    return results


@router.post("/cases/{case_id}/accept", response_model=HospitalAcceptResponse)
async def accept_case_endpoint(
    case_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_roles(UserRole.HOSPITAL))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> HospitalAcceptResponse:
    """Accept a notified emergency case and auto-dispatch the nearest available ambulance."""
    res = await db.execute(select(Case).where(Case.id == case_id).with_for_update())
    case = res.scalar_one_or_none()
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")

    updated_case, ambulance, warning, _msgs = await accept_hospital_case(db, case, current_user)
    amb_summary = (
        AmbulanceDispatchSummary(
            id=ambulance.id,
            vehicle_number=ambulance.vehicle_number,
            status=ambulance.status,
            is_simulated=ambulance.is_simulated,
        )
        if ambulance is not None
        else None
    )
    return HospitalAcceptResponse(
        case_id=updated_case.id,
        case_code=updated_case.case_code,
        status=updated_case.status,
        ambulance=amb_summary,
        dispatch_warning=warning,
        estimated_arrival_at=updated_case.estimated_arrival_at,
    )


@router.post("/cases/{case_id}/decline", response_model=HospitalDeclineResponse)
async def decline_case_endpoint(
    case_id: uuid.UUID,
    payload: HospitalDeclineRequest,
    current_user: Annotated[User, Depends(require_roles(UserRole.HOSPITAL))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> HospitalDeclineResponse:
    """Decline a notified emergency case and immediately escalate to the next nearest hospital."""
    res = await db.execute(select(Case).where(Case.id == case_id).with_for_update())
    case = res.scalar_one_or_none()
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if case.hospital_id != current_user.hospital_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Case is not assigned to your hospital.",
        )
    if case.status != CaseStatus.HOSPITAL_NOTIFIED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot decline case in status '{case.status.value}'.",
        )

    updated_case, next_hosp, ws_msgs = await escalate_or_decline_case(
        db,
        case,
        actor_type=ActorType.HOSPITAL,
        actor_id=current_user.id,
        reason=payload.reason,
        is_timeout=False,
    )
    await db.commit()
    await db.refresh(updated_case)

    for rooms, event_name, data in ws_msgs:
        await ws_manager.broadcast_to_rooms(rooms, event_name, updated_case.id, data)

    return HospitalDeclineResponse(
        case_id=updated_case.id,
        case_code=updated_case.case_code,
        status=updated_case.status,
        escalated_to_hospital_id=next_hosp.id if next_hosp else None,
        escalated_to_hospital_name=next_hosp.name if next_hosp else None,
    )


@router.patch("/cases/{case_id}/status", response_model=HospitalAcceptResponse)
async def update_hospital_case_status(
    case_id: uuid.UUID,
    payload: HospitalCaseStatusUpdateRequest,
    current_user: Annotated[User, Depends(require_roles(UserRole.HOSPITAL))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> HospitalAcceptResponse:
    """Allow hospital staff to close an AT_HOSPITAL case or mark pre-arrival FALSE_ALARM."""
    res = await db.execute(select(Case).where(Case.id == case_id).with_for_update())
    case = res.scalar_one_or_none()
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")
    if case.hospital_id != current_user.hospital_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Case is not assigned to your hospital.",
        )

    valid = (
        payload.status == CaseStatus.CLOSED and case.status == CaseStatus.AT_HOSPITAL
    ) or (
        payload.status == CaseStatus.FALSE_ALARM
        and case.status
        not in {CaseStatus.ARRIVED, CaseStatus.AT_HOSPITAL, CaseStatus.CLOSED, CaseStatus.FALSE_ALARM}
    )
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invalid hospital status transition from '{case.status.value}' to '{payload.status.value}'.",
        )

    prev_status = case.status
    case.status = payload.status
    case.closed_at = datetime.now(UTC)
    if payload.notes is not None:
        case.notes = payload.notes

    if case.ambulance_id is not None:
        amb = (
            await db.execute(
                select(Ambulance).where(Ambulance.id == case.ambulance_id).with_for_update()
            )
        ).scalar_one_or_none()
        if amb is not None:
            amb.status = AmbulanceStatus.AVAILABLE

    record_case_event(
        db,
        case_id=case.id,
        from_status=prev_status,
        to_status=payload.status,
        actor_type=ActorType.HOSPITAL,
        actor_id=current_user.id,
        message=payload.notes or f"Hospital updated case status to {payload.status.value}.",
    )
    await db.commit()
    await db.refresh(case)

    rooms = [f"patient:{case.patient_id}", f"hospital:{case.hospital_id}", "admin:all"]
    await ws_manager.broadcast_to_rooms(
        rooms,
        "case.status_changed",
        case.id,
        {
            "case_code": case.case_code,
            "from_status": prev_status.value,
            "to_status": payload.status.value,
            "actor_type": ActorType.HOSPITAL.value,
            "estimated_arrival_at": None,
        },
    )

    return HospitalAcceptResponse(
        case_id=case.id,
        case_code=case.case_code,
        status=case.status,
        estimated_arrival_at=case.estimated_arrival_at,
    )
