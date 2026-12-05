"""Patient profile, emergency contacts, locations, and case history (/api/v1/patients)."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.database import get_db
from app.models import (
    Ambulance,
    Case,
    EmergencyContact,
    Hospital,
    Patient,
    PatientLocation,
    User,
    UserRole,
)
from app.schemas.cases import CaseAmbulanceSummary, CaseDetailResponse, CaseHospitalSummary
from app.schemas.patients import (
    EmergencyContactCreateRequest,
    EmergencyContactResponse,
    PatientLocationRequest,
    PatientLocationResponse,
    PatientProfileResponse,
    PatientProfileUpdateRequest,
)
from app.services.dispatch_engine import extract_lat_lng, make_wkt_point

router = APIRouter(prefix="/patients", tags=["patients"])


async def _get_patient_for_user(db: AsyncSession, user: User) -> Patient:
    res = await db.execute(select(Patient).where(Patient.user_id == user.id))
    patient = res.scalar_one_or_none()
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient profile not found.",
        )
    return patient


@router.get("/me", response_model=PatientProfileResponse)
async def get_my_profile(
    current_user: Annotated[User, Depends(require_roles(UserRole.PATIENT))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PatientProfileResponse:
    patient = await _get_patient_for_user(db, current_user)
    home_lat = home_lng = None
    if patient.home_location is not None:
        home_lat, home_lng = await extract_lat_lng(db, patient.home_location)

    return PatientProfileResponse(
        id=patient.id,
        user_id=current_user.id,
        full_name=current_user.full_name,
        email=current_user.email,
        phone=current_user.phone,
        date_of_birth=patient.date_of_birth,
        blood_group=patient.blood_group,
        allergies=patient.allergies,
        medical_conditions=patient.medical_conditions,
        home_address=patient.home_address,
        home_lat=home_lat,
        home_lng=home_lng,
    )


@router.put("/me", response_model=PatientProfileResponse)
async def update_my_profile(
    payload: PatientProfileUpdateRequest,
    current_user: Annotated[User, Depends(require_roles(UserRole.PATIENT))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PatientProfileResponse:
    patient = await _get_patient_for_user(db, current_user)
    if payload.date_of_birth is not None:
        patient.date_of_birth = payload.date_of_birth
    if payload.blood_group is not None:
        patient.blood_group = payload.blood_group
    if payload.allergies is not None:
        patient.allergies = payload.allergies
    if payload.medical_conditions is not None:
        patient.medical_conditions = payload.medical_conditions
    if payload.home_address is not None:
        patient.home_address = payload.home_address
    if payload.home_lat is not None and payload.home_lng is not None:
        patient.home_location = make_wkt_point(payload.home_lat, payload.home_lng)

    await db.commit()
    await db.refresh(patient)
    return await get_my_profile(current_user, db)


@router.get("/me/contacts", response_model=list[EmergencyContactResponse])
async def list_my_contacts(
    current_user: Annotated[User, Depends(require_roles(UserRole.PATIENT))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[EmergencyContactResponse]:
    patient = await _get_patient_for_user(db, current_user)
    rows = (
        (
            await db.execute(
                select(EmergencyContact)
                .where(EmergencyContact.patient_id == patient.id)
                .order_by(EmergencyContact.priority_order)
            )
        )
        .scalars()
        .all()
    )
    return [
        EmergencyContactResponse(
            id=c.id,
            patient_id=c.patient_id,
            name=c.name,
            relationship=c.relationship_label,
            phone=c.phone,
            telegram_chat_id=c.telegram_chat_id,
            priority_order=c.priority_order,
        )
        for c in rows
    ]


@router.post(
    "/me/contacts",
    response_model=EmergencyContactResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_my_contact(
    payload: EmergencyContactCreateRequest,
    current_user: Annotated[User, Depends(require_roles(UserRole.PATIENT))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> EmergencyContactResponse:
    patient = await _get_patient_for_user(db, current_user)
    contact = EmergencyContact(
        patient_id=patient.id,
        name=payload.name,
        relationship_label=payload.relationship,
        phone=payload.phone,
        telegram_chat_id=payload.telegram_chat_id,
        priority_order=payload.priority_order,
    )
    db.add(contact)
    await db.commit()
    await db.refresh(contact)
    return EmergencyContactResponse(
        id=contact.id,
        patient_id=contact.patient_id,
        name=contact.name,
        relationship=contact.relationship_label,
        phone=contact.phone,
        telegram_chat_id=contact.telegram_chat_id,
        priority_order=contact.priority_order,
    )


@router.delete("/me/contacts/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_my_contact(
    contact_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_roles(UserRole.PATIENT))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    patient = await _get_patient_for_user(db, current_user)
    res = await db.execute(
        select(EmergencyContact).where(
            EmergencyContact.id == contact_id,
            EmergencyContact.patient_id == patient.id,
        )
    )
    contact = res.scalar_one_or_none()
    if contact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found.")
    await db.delete(contact)
    await db.commit()


@router.post("/me/location", response_model=PatientLocationResponse, status_code=status.HTTP_201_CREATED)
async def report_my_location(
    payload: PatientLocationRequest,
    current_user: Annotated[User, Depends(require_roles(UserRole.PATIENT))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PatientLocationResponse:
    """Record Patient PWA's last-known GPS fix (Priority-2 fallback)."""
    patient = await _get_patient_for_user(db, current_user)
    loc = PatientLocation(
        patient_id=patient.id,
        location=make_wkt_point(payload.lat, payload.lng),
        accuracy_m=payload.accuracy_m,
        recorded_at=payload.recorded_at or datetime.now(UTC),
    )
    db.add(loc)
    await db.commit()
    await db.refresh(loc)
    return PatientLocationResponse(id=loc.id, recorded_at=loc.recorded_at)


@router.get("/me/cases", response_model=list[CaseDetailResponse])
async def list_my_cases(
    current_user: Annotated[User, Depends(require_roles(UserRole.PATIENT))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[CaseDetailResponse]:
    """Return authorized emergency case history for the authenticated patient."""
    patient = await _get_patient_for_user(db, current_user)
    cases = (
        (
            await db.execute(
                select(Case)
                .where(Case.patient_id == patient.id)
                .order_by(desc(Case.created_at))
            )
        )
        .scalars()
        .all()
    )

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
