"""Driver operations endpoints (/api/v1/drivers)."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.database import get_db
from app.models import (
    ActorType,
    Ambulance,
    AmbulanceStatus,
    Case,
    CaseStatus,
    Hospital,
    User,
    UserRole,
)
from app.schemas.drivers import (
    DriverAssignmentResponse,
    DriverAvailabilityRequest,
    DriverAvailabilityResponse,
    DriverCaseStatusRequest,
    DriverCaseStatusResponse,
    DriverLocationUpdateRequest,
    DriverLocationUpdateResponse,
    GeoPointOut,
    RouteInfoOut,
)
from app.services.dispatch_engine import extract_lat_lng, make_wkt_point, record_case_event
from app.services.osrm_client import calculate_route_and_eta
from app.services.ws_manager import ws_manager

router = APIRouter(prefix="/drivers", tags=["drivers"])

ACTIVE_DRIVER_CASE_STATUSES = {
    CaseStatus.AMBULANCE_ASSIGNED,
    CaseStatus.EN_ROUTE,
    CaseStatus.ARRIVED,
}

ALLOWED_DRIVER_TRANSITIONS: dict[CaseStatus, tuple[CaseStatus, AmbulanceStatus]] = {
    CaseStatus.AMBULANCE_ASSIGNED: (CaseStatus.EN_ROUTE, AmbulanceStatus.EN_ROUTE),
    CaseStatus.EN_ROUTE: (CaseStatus.ARRIVED, AmbulanceStatus.ARRIVED),
    CaseStatus.ARRIVED: (CaseStatus.AT_HOSPITAL, AmbulanceStatus.AT_HOSPITAL),
}


async def _get_driver_ambulance(db: AsyncSession, driver_user: User) -> Ambulance:
    res = await db.execute(select(Ambulance).where(Ambulance.driver_user_id == driver_user.id))
    ambulance = res.scalar_one_or_none()
    if ambulance is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No ambulance is assigned to this driver account.",
        )
    return ambulance


@router.get("/me/assignment", response_model=DriverAssignmentResponse)
async def get_my_assignment(
    current_user: Annotated[User, Depends(require_roles(UserRole.DRIVER))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DriverAssignmentResponse:
    """Return the driver's ambulance and active assigned case with OSRM/Haversine route."""
    ambulance = await _get_driver_ambulance(db, current_user)

    case_res = await db.execute(
        select(Case)
        .where(
            Case.ambulance_id == ambulance.id,
            Case.status.in_(ACTIVE_DRIVER_CASE_STATUSES),
        )
        .order_by(desc(Case.created_at))
        .limit(1)
    )
    case = case_res.scalar_one_or_none()
    if case is None:
        return DriverAssignmentResponse(
            has_assignment=False,
            ambulance_id=ambulance.id,
            vehicle_number=ambulance.vehicle_number,
            ambulance_status=ambulance.status,
            ambulance_is_simulated=ambulance.is_simulated,
        )

    pickup_lat, pickup_lng = await extract_lat_lng(db, case.incident_location)
    hosp_res = await db.execute(select(Hospital).where(Hospital.id == case.hospital_id))
    hospital = hosp_res.scalar_one_or_none()

    hosp_name = hospital.name if hospital else None
    hosp_point = None
    h_lat = h_lng = None
    if hospital is not None:
        h_lat, h_lng = await extract_lat_lng(db, hospital.location)
        hosp_point = GeoPointOut(lat=h_lat, lng=h_lng, is_simulated=hospital.is_simulated)

    route_out = None
    if ambulance.current_location is not None:
        amb_lat, amb_lng = await extract_lat_lng(db, ambulance.current_location)
        if case.status == CaseStatus.ARRIVED and h_lat is not None and h_lng is not None:
            dest_lat, dest_lng = h_lat, h_lng
        else:
            dest_lat, dest_lng = pickup_lat, pickup_lng
        route_res = await calculate_route_and_eta(amb_lat, amb_lng, dest_lat, dest_lng)
        route_out = RouteInfoOut(
            distance_meters=route_res.distance_meters,
            duration_seconds=route_res.duration_seconds,
            eta_at=route_res.eta_at,
            geometry_geojson=route_res.geometry_geojson,
            route_source=route_res.route_source,
            is_simulated_eta=route_res.is_simulated_eta,
        )

    return DriverAssignmentResponse(
        has_assignment=True,
        ambulance_id=ambulance.id,
        vehicle_number=ambulance.vehicle_number,
        ambulance_status=ambulance.status,
        ambulance_is_simulated=ambulance.is_simulated,
        case_id=case.id,
        case_code=case.case_code,
        case_status=case.status,
        pickup=GeoPointOut(lat=pickup_lat, lng=pickup_lng, is_simulated=False),
        hospital_name=hosp_name,
        hospital_location=hosp_point,
        route=route_out,
    )


@router.post("/me/location", response_model=DriverLocationUpdateResponse)
async def update_my_location(
    payload: DriverLocationUpdateRequest,
    current_user: Annotated[User, Depends(require_roles(UserRole.DRIVER))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DriverLocationUpdateResponse:
    """Update live ambulance GPS, recalculate ETA if assigned, and broadcast over WS."""
    ambulance = await _get_driver_ambulance(db, current_user)
    ambulance.current_location = make_wkt_point(payload.lat, payload.lng)
    ambulance.last_location_at = datetime.now(UTC)

    case_res = await db.execute(
        select(Case)
        .where(
            Case.ambulance_id == ambulance.id,
            Case.status.in_(ACTIVE_DRIVER_CASE_STATUSES),
        )
        .order_by(desc(Case.created_at))
        .limit(1)
    )
    active_case = case_res.scalar_one_or_none()

    eta: datetime | None = None
    route_source: str | None = None
    is_simulated_eta: bool | None = None

    if active_case is not None:
        if active_case.status == CaseStatus.ARRIVED and active_case.hospital_id is not None:
            hosp = (
                await db.execute(select(Hospital).where(Hospital.id == active_case.hospital_id))
            ).scalar_one()
            dest_lat, dest_lng = await extract_lat_lng(db, hosp.location)
        else:
            dest_lat, dest_lng = await extract_lat_lng(db, active_case.incident_location)

        route_res = await calculate_route_and_eta(payload.lat, payload.lng, dest_lat, dest_lng)
        eta = route_res.eta_at
        route_source = route_res.route_source
        is_simulated_eta = route_res.is_simulated_eta
        active_case.estimated_arrival_at = eta

    await db.commit()

    if active_case is not None:
        rooms = [f"patient:{active_case.patient_id}", "admin:all"]
        if active_case.hospital_id is not None:
            rooms.append(f"hospital:{active_case.hospital_id}")
        await ws_manager.broadcast_to_rooms(
            rooms,
            "ambulance.location_updated",
            active_case.id,
            {
                "ambulance_id": str(ambulance.id),
                "lat": payload.lat,
                "lng": payload.lng,
                "heading_deg": payload.heading_deg,
                "speed_kmh": payload.speed_kmh,
                "is_simulated": payload.is_simulated or ambulance.is_simulated,
                "estimated_arrival_at": eta.isoformat() if eta else None,
                "route_source": route_source,
                "is_simulated_eta": is_simulated_eta,
            },
        )

    return DriverLocationUpdateResponse(
        ambulance_id=ambulance.id,
        lat=payload.lat,
        lng=payload.lng,
        is_simulated=payload.is_simulated or ambulance.is_simulated,
        estimated_arrival_at=eta,
        route_source=route_source,
        is_simulated_eta=is_simulated_eta,
    )


@router.patch("/me/cases/{case_id}/status", response_model=DriverCaseStatusResponse)
async def update_driver_case_status(
    case_id: uuid.UUID,
    payload: DriverCaseStatusRequest,
    current_user: Annotated[User, Depends(require_roles(UserRole.DRIVER))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DriverCaseStatusResponse:
    """Advance an assigned case through EN_ROUTE -> ARRIVED -> AT_HOSPITAL."""
    # Consistent lock order: lock Case first, then Ambulance
    case_res = await db.execute(select(Case).where(Case.id == case_id).with_for_update())
    case = case_res.scalar_one_or_none()
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")

    amb_res = await db.execute(
        select(Ambulance).where(Ambulance.driver_user_id == current_user.id).with_for_update()
    )
    ambulance = amb_res.scalar_one_or_none()
    if ambulance is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No ambulance is assigned to this driver account.",
        )

    if case.ambulance_id != ambulance.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Case is not assigned to your ambulance.",
        )

    expected = ALLOWED_DRIVER_TRANSITIONS.get(case.status)
    if expected is None or payload.status != expected[0]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Invalid driver status transition from '{case.status.value}' "
                f"to '{payload.status.value}'."
            ),
        )

    prev_status = case.status
    next_case_status, next_amb_status = expected
    case.status = next_case_status
    ambulance.status = next_amb_status

    record_case_event(
        db,
        case_id=case.id,
        from_status=prev_status,
        to_status=next_case_status,
        actor_type=ActorType.DRIVER,
        actor_id=current_user.id,
        message=f"Driver updated status to {next_case_status.value}.",
        metadata={"ambulance_id": str(ambulance.id), "vehicle_number": ambulance.vehicle_number},
    )
    await db.commit()
    await db.refresh(case)

    rooms = [f"patient:{case.patient_id}", f"driver:{current_user.id}", "admin:all"]
    if case.hospital_id is not None:
        rooms.append(f"hospital:{case.hospital_id}")
    await ws_manager.broadcast_to_rooms(
        rooms,
        "case.status_changed",
        case.id,
        {
            "case_code": case.case_code,
            "from_status": prev_status.value,
            "to_status": next_case_status.value,
            "actor_type": ActorType.DRIVER.value,
            "estimated_arrival_at": (
                case.estimated_arrival_at.isoformat() if case.estimated_arrival_at else None
            ),
        },
    )

    return DriverCaseStatusResponse(
        case_id=case.id,
        case_code=case.case_code,
        status=case.status,
        ambulance_status=ambulance.status,
    )


@router.patch("/me/status", response_model=DriverAvailabilityResponse)
async def update_driver_availability(
    payload: DriverAvailabilityRequest,
    current_user: Annotated[User, Depends(require_roles(UserRole.DRIVER))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DriverAvailabilityResponse:
    """Toggle driver availability (AVAILABLE / OFFLINE) when no active case is assigned."""
    if payload.status not in {AmbulanceStatus.AVAILABLE, AmbulanceStatus.OFFLINE}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Driver availability status must be AVAILABLE or OFFLINE.",
        )

    amb_res = await db.execute(
        select(Ambulance).where(Ambulance.driver_user_id == current_user.id).with_for_update()
    )
    ambulance = amb_res.scalar_one_or_none()
    if ambulance is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No ambulance is assigned to this driver account.",
        )

    active_case = (
        await db.execute(
            select(Case.id)
            .where(
                Case.ambulance_id == ambulance.id,
                Case.status.in_(ACTIVE_DRIVER_CASE_STATUSES),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if active_case is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot change availability while assigned to an active emergency case.",
        )

    ambulance.status = payload.status
    await db.commit()
    await db.refresh(ambulance)
    return DriverAvailabilityResponse(
        ambulance_id=ambulance.id,
        vehicle_number=ambulance.vehicle_number,
        status=ambulance.status,
    )
