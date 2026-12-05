"""Admin overview list endpoints (/api/v1/admin)."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.database import get_db
from app.models import Ambulance, Case, Hospital, User, UserRole
from app.schemas.admin import AdminAmbulanceSummary, AdminHospitalSummary
from app.schemas.cases import CaseAmbulanceSummary, CaseDetailResponse, CaseHospitalSummary
from app.services.dispatch_engine import extract_lat_lng

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/cases", response_model=list[CaseDetailResponse])
async def list_all_cases_admin(
    _admin: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[CaseDetailResponse]:
    """List all emergency cases for the Admin overview dashboard."""
    cases = (await db.execute(select(Case).order_by(desc(Case.created_at)))).scalars().all()
    results: list[CaseDetailResponse] = []
    for case in cases:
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

        results.append(
            CaseDetailResponse(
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
        )
    return results


@router.get("/hospitals", response_model=list[AdminHospitalSummary])
async def list_all_hospitals_admin(
    _admin: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[AdminHospitalSummary]:
    """List all registered (simulated) hospitals for the Admin dashboard."""
    hospitals = (await db.execute(select(Hospital).order_by(Hospital.name))).scalars().all()
    results: list[AdminHospitalSummary] = []
    for h in hospitals:
        lat, lng = await extract_lat_lng(db, h.location)
        results.append(
            AdminHospitalSummary(
                id=h.id,
                name=h.name,
                address=h.address,
                phone=h.phone,
                lat=lat,
                lng=lng,
                is_accepting_cases=h.is_accepting_cases,
                available_er_beds=h.available_er_beds,
                is_simulated=h.is_simulated,
            )
        )
    return results


@router.get("/ambulances", response_model=list[AdminAmbulanceSummary])
async def list_all_ambulances_admin(
    _admin: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[AdminAmbulanceSummary]:
    """List all registered (simulated) ambulances for the Admin dashboard."""
    ambulances = (
        (await db.execute(select(Ambulance).order_by(Ambulance.vehicle_number)))
        .scalars()
        .all()
    )
    results: list[AdminAmbulanceSummary] = []
    for a in ambulances:
        lat = lng = None
        if a.current_location is not None:
            lat, lng = await extract_lat_lng(db, a.current_location)
        results.append(
            AdminAmbulanceSummary(
                id=a.id,
                hospital_id=a.hospital_id,
                driver_user_id=a.driver_user_id,
                vehicle_number=a.vehicle_number,
                status=a.status,
                current_lat=lat,
                current_lng=lng,
                last_location_at=a.last_location_at,
                is_simulated=a.is_simulated,
            )
        )
    return results
