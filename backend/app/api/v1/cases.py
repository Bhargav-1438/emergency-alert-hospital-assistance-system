"""Case tracking, event history, cancellation, and expense endpoints (/api/v1/cases)."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.models import (
    ActorType,
    Ambulance,
    AmbulanceStatus,
    Case,
    CaseEvent,
    CaseExpense,
    CaseStatus,
    Hospital,
    Patient,
    User,
    UserRole,
)
from app.schemas.cases import (
    CaseAmbulanceSummary,
    CaseDetailResponse,
    CaseEventResponse,
    CaseExpenseCreateRequest,
    CaseExpenseResponse,
    CaseHospitalSummary,
)
from app.services.dispatch_engine import extract_lat_lng, record_case_event
from app.services.ws_manager import ws_manager

router = APIRouter(prefix="/cases", tags=["cases"])

NON_CANCELLABLE_STATUSES = {
    CaseStatus.ARRIVED,
    CaseStatus.AT_HOSPITAL,
    CaseStatus.CLOSED,
    CaseStatus.FALSE_ALARM,
}


async def _authorize_case_access(
    db: AsyncSession,
    case_id: uuid.UUID,
    user: User,
    *,
    for_update: bool = False,
) -> Case:
    stmt = select(Case).where(Case.id == case_id)
    if for_update:
        stmt = stmt.with_for_update()
    case_res = await db.execute(stmt)
    case = case_res.scalar_one_or_none()
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")

    if user.role == UserRole.ADMIN:
        return case
    if user.role == UserRole.PATIENT:
        pat_id = (
            await db.execute(select(Patient.id).where(Patient.user_id == user.id))
        ).scalar_one_or_none()
        if pat_id == case.patient_id:
            return case
    elif user.role == UserRole.HOSPITAL:
        if user.hospital_id is not None and case.hospital_id == user.hospital_id:
            return case
    elif user.role == UserRole.DRIVER:
        amb_id = (
            await db.execute(select(Ambulance.id).where(Ambulance.driver_user_id == user.id))
        ).scalar_one_or_none()
        if amb_id is not None and case.ambulance_id == amb_id:
            return case

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You are not authorized to access this case.",
    )


@router.get("/{case_id}", response_model=CaseDetailResponse)
async def get_case_detail(
    case_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CaseDetailResponse:
    """Return authorized case tracking details including Leaflet-compatible coordinates."""
    case = await _authorize_case_access(db, case_id, current_user)
    inc_lat, inc_lng = await extract_lat_lng(db, case.incident_location)

    hosp_summary = None
    if case.hospital_id is not None:
        hosp = (
            await db.execute(select(Hospital).where(Hospital.id == case.hospital_id))
        ).scalar_one_or_none()
        if hosp is not None:
            h_lat, h_lng = await extract_lat_lng(db, hosp.location)
            hosp_summary = CaseHospitalSummary(
                id=hosp.id,
                name=hosp.name,
                address=hosp.address,
                phone=hosp.phone,
                lat=h_lat,
                lng=h_lng,
                is_simulated=hosp.is_simulated,
            )

    amb_summary = None
    if case.ambulance_id is not None:
        amb = (
            await db.execute(select(Ambulance).where(Ambulance.id == case.ambulance_id))
        ).scalar_one_or_none()
        if amb is not None:
            a_lat = a_lng = None
            if amb.current_location is not None:
                a_lat, a_lng = await extract_lat_lng(db, amb.current_location)
            amb_summary = CaseAmbulanceSummary(
                id=amb.id,
                vehicle_number=amb.vehicle_number,
                status=amb.status,
                current_lat=a_lat,
                current_lng=a_lng,
                last_location_at=amb.last_location_at,
                is_simulated=amb.is_simulated,
            )

    return CaseDetailResponse(
        id=case.id,
        case_code=case.case_code,
        status=case.status,
        trigger_type=case.trigger_type,
        location_source=case.location_source,
        incident_lat=inc_lat,
        incident_lng=inc_lng,
        hospital=hosp_summary,
        ambulance=amb_summary,
        estimated_arrival_at=case.estimated_arrival_at,
        escalation_count=case.escalation_count,
        notes=case.notes,
        created_at=case.created_at,
        closed_at=case.closed_at,
    )


@router.get("/{case_id}/events", response_model=list[CaseEventResponse])
async def get_case_events(
    case_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[CaseEventResponse]:
    """Return chronological case_events audit trail for an authorized user."""
    case = await _authorize_case_access(db, case_id, current_user)
    events = (
        (
            await db.execute(
                select(CaseEvent)
                .where(CaseEvent.case_id == case.id)
                .order_by(CaseEvent.created_at, CaseEvent.id)
            )
        )
        .scalars()
        .all()
    )
    return [
        CaseEventResponse(
            id=e.id,
            case_id=e.case_id,
            from_status=e.from_status,
            to_status=e.to_status,
            actor_type=e.actor_type,
            actor_id=e.actor_id,
            message=e.message,
            metadata=e.event_metadata,
            created_at=e.created_at,
        )
        for e in events
    ]


@router.post("/{case_id}/cancel", response_model=CaseDetailResponse)
async def cancel_case_as_false_alarm(
    case_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_roles(UserRole.PATIENT))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CaseDetailResponse:
    """Allow the patient to cancel an active pre-arrival case as FALSE_ALARM."""
    case = await _authorize_case_access(db, case_id, current_user, for_update=True)
    if case.status in NON_CANCELLABLE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot cancel case in status '{case.status.value}'.",
        )

    prev_status = case.status
    case.status = CaseStatus.FALSE_ALARM
    case.closed_at = datetime.now(UTC)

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
        to_status=CaseStatus.FALSE_ALARM,
        actor_type=ActorType.PATIENT,
        actor_id=current_user.id,
        message="Case cancelled by patient as false alarm.",
    )
    await db.commit()

    rooms = [f"patient:{case.patient_id}", "admin:all"]
    if case.hospital_id is not None:
        rooms.append(f"hospital:{case.hospital_id}")
    await ws_manager.broadcast_to_rooms(
        rooms,
        "case.status_changed",
        case.id,
        {
            "case_code": case.case_code,
            "from_status": prev_status.value,
            "to_status": CaseStatus.FALSE_ALARM.value,
            "actor_type": ActorType.PATIENT.value,
            "estimated_arrival_at": None,
        },
    )

    return await get_case_detail(case_id, current_user, db)


@router.get("/{case_id}/expenses", response_model=list[CaseExpenseResponse])
async def list_case_expenses(
    case_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_roles(UserRole.PATIENT, UserRole.HOSPITAL, UserRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[CaseExpenseResponse]:
    """List expenses for an authorized patient, hospital, or admin (drivers denied 403)."""
    case = await _authorize_case_access(db, case_id, current_user)
    rows = (
        (
            await db.execute(
                select(CaseExpense)
                .where(CaseExpense.case_id == case.id)
                .order_by(CaseExpense.created_at)
            )
        )
        .scalars()
        .all()
    )
    return [
        CaseExpenseResponse(
            id=r.id,
            case_id=r.case_id,
            recorded_by_user_id=r.recorded_by_user_id,
            category=r.category,
            description=r.description,
            amount_cents=r.amount_cents,
            currency=r.currency,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post(
    "/{case_id}/expenses",
    response_model=CaseExpenseResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_case_expense(
    case_id: uuid.UUID,
    payload: CaseExpenseCreateRequest,
    current_user: Annotated[User, Depends(require_roles(UserRole.HOSPITAL, UserRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CaseExpenseResponse:
    """Record a case expense (hospital assigned to case or admin)."""
    case = await _authorize_case_access(db, case_id, current_user)
    expense = CaseExpense(
        case_id=case.id,
        recorded_by_user_id=current_user.id,
        category=payload.category,
        description=payload.description,
        amount_cents=payload.amount_cents,
        currency=payload.currency,
    )
    db.add(expense)
    await db.commit()
    await db.refresh(expense)

    rooms = [f"patient:{case.patient_id}"]
    if case.hospital_id is not None:
        rooms.append(f"hospital:{case.hospital_id}")
    await ws_manager.broadcast_to_rooms(
        rooms,
        "case.expense_added",
        case.id,
        {
            "expense_id": str(expense.id),
            "category": expense.category.value,
            "amount_cents": expense.amount_cents,
            "currency": expense.currency,
        },
    )

    return CaseExpenseResponse(
        id=expense.id,
        case_id=expense.case_id,
        recorded_by_user_id=expense.recorded_by_user_id,
        category=expense.category,
        description=expense.description,
        amount_cents=expense.amount_cents,
        currency=expense.currency,
        created_at=expense.created_at,
    )
