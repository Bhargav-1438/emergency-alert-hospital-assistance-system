"""Idempotent development seed data for Guntur, Andhra Pradesh, India (INR).

All hospitals, ambulances, patients, and devices created by this script are
SYNTHETIC / SIMULATED records for software development only. They do NOT
represent live emergency-service integrations.
"""

import asyncio
from datetime import date

from geoalchemy2.elements import WKTElement
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.core.security import hash_device_api_key, hash_password
from app.models import (
    Ambulance,
    AmbulanceStatus,
    Device,
    EmergencyContact,
    Hospital,
    Patient,
    User,
    UserRole,
)

# Guntur, Andhra Pradesh, India simulated hospitals (clearly labelled)
SIMULATED_GUNTUR_HOSPITALS = [
    {
        "name": "Guntur General Emergency Center (Simulated)",
        "address": "Kanna Vari Thota, Guntur, Andhra Pradesh 522004",
        "phone": "+918632220001",
        "lat": 16.3067,
        "lng": 80.4365,
        "available_er_beds": 8,
        "staff_email": "er.gunturgeneral@sim.csp.local",
        "staff_name": "Dr. Kavya Rao (Simulated)",
        "vehicle_number": "AP07-SIM-101",
        "driver_email": "driver.101@sim.csp.local",
        "driver_name": "Ramesh Babu (Simulated)",
        "amb_lat": 16.3095,
        "amb_lng": 80.4402,
    },
    {
        "name": "Brodipet Trauma & Care Hospital (Simulated)",
        "address": "Brodipet 4th Lane, Guntur, Andhra Pradesh 522002",
        "phone": "+918632220002",
        "lat": 16.3021,
        "lng": 80.4428,
        "available_er_beds": 5,
        "staff_email": "er.brodipet@sim.csp.local",
        "staff_name": "Dr. Suresh Varma (Simulated)",
        "vehicle_number": "AP07-SIM-102",
        "driver_email": "driver.102@sim.csp.local",
        "driver_name": "Naresh Kumar (Simulated)",
        "amb_lat": 16.2980,
        "amb_lng": 80.4470,
    },
    {
        "name": "Lakshmipuram Multi-Specialty ER (Simulated)",
        "address": "Lakshmipuram Main Road, Guntur, Andhra Pradesh 522007",
        "phone": "+918632220003",
        "lat": 16.3145,
        "lng": 80.4210,
        "available_er_beds": 6,
        "staff_email": "er.lakshmipuram@sim.csp.local",
        "staff_name": "Dr. Ananya Reddy (Simulated)",
        "vehicle_number": "AP07-SIM-103",
        "driver_email": "driver.103@sim.csp.local",
        "driver_name": "Venkat Rao (Simulated)",
        "amb_lat": 16.3180,
        "amb_lng": 80.4255,
    },
]

DEV_DEFAULT_PASSWORD = "DevPassword!123"
DEV_SIM_DEVICE_UID = "WB-GNT-SIM-001"
DEV_SIM_DEVICE_KEY = "csp_dev_simulated_guntur_001"


def _point(lat: float, lng: float) -> WKTElement:
    return WKTElement(f"POINT({lng} {lat})", srid=4326)


async def seed_database(db: AsyncSession) -> dict[str, int]:
    """Populate Guntur simulated hospitals, ambulances, drivers, and fake patient data."""
    created_counts = {"hospitals": 0, "users": 0, "ambulances": 0, "patients": 0, "devices": 0}

    # 1. Admin user
    admin_res = await db.execute(select(User).where(User.email == "admin@sim.csp.local"))
    if admin_res.scalar_one_or_none() is None:
        db.add(
            User(
                email="admin@sim.csp.local",
                password_hash=hash_password(DEV_DEFAULT_PASSWORD),
                full_name="CSP System Admin (Simulated)",
                phone="+918632200000",
                role=UserRole.ADMIN,
            )
        )
        created_counts["users"] += 1

    # 2. Simulated Hospitals, Hospital Staff & Ambulances
    for item in SIMULATED_GUNTUR_HOSPITALS:
        hosp_res = await db.execute(select(Hospital).where(Hospital.name == item["name"]))
        hospital = hosp_res.scalar_one_or_none()
        if hospital is None:
            hospital = Hospital(
                name=item["name"],
                address=item["address"],
                phone=item["phone"],
                location=_point(item["lat"], item["lng"]),
                is_accepting_cases=True,
                available_er_beds=item["available_er_beds"],
                is_simulated=True,
            )
            db.add(hospital)
            await db.flush()
            created_counts["hospitals"] += 1

        staff_res = await db.execute(select(User).where(User.email == item["staff_email"]))
        if staff_res.scalar_one_or_none() is None:
            db.add(
                User(
                    email=item["staff_email"],
                    password_hash=hash_password(DEV_DEFAULT_PASSWORD),
                    full_name=item["staff_name"],
                    phone=item["phone"],
                    role=UserRole.HOSPITAL,
                    hospital_id=hospital.id,
                )
            )
            created_counts["users"] += 1

        driver_res = await db.execute(select(User).where(User.email == item["driver_email"]))
        driver = driver_res.scalar_one_or_none()
        if driver is None:
            driver = User(
                email=item["driver_email"],
                password_hash=hash_password(DEV_DEFAULT_PASSWORD),
                full_name=item["driver_name"],
                phone="+918632299999",
                role=UserRole.DRIVER,
            )
            db.add(driver)
            await db.flush()
            created_counts["users"] += 1

        amb_res = await db.execute(
            select(Ambulance).where(Ambulance.vehicle_number == item["vehicle_number"])
        )
        if amb_res.scalar_one_or_none() is None:
            db.add(
                Ambulance(
                    hospital_id=hospital.id,
                    driver_user_id=driver.id,
                    vehicle_number=item["vehicle_number"],
                    status=AmbulanceStatus.AVAILABLE,
                    current_location=_point(item["amb_lat"], item["amb_lng"]),
                    is_simulated=True,
                )
            )
            created_counts["ambulances"] += 1

    # 3. Fake Patient, Emergency Contact & Simulated Wristband
    patient_user_res = await db.execute(select(User).where(User.email == "patient.demo@sim.csp.local"))
    patient_user = patient_user_res.scalar_one_or_none()
    if patient_user is None:
        patient_user = User(
            email="patient.demo@sim.csp.local",
            password_hash=hash_password(DEV_DEFAULT_PASSWORD),
            full_name="Karthikeya Prasad (Fake Demo Patient)",
            phone="+919848000001",
            role=UserRole.PATIENT,
        )
        db.add(patient_user)
        await db.flush()
        created_counts["users"] += 1

    pat_res = await db.execute(select(Patient).where(Patient.user_id == patient_user.id))
    patient = pat_res.scalar_one_or_none()
    if patient is None:
        patient = Patient(
            user_id=patient_user.id,
            date_of_birth=date(1992, 8, 14),
            blood_group="O+",
            allergies="None reported (Synthetic)",
            medical_conditions="Mild hypertension (Synthetic)",
            home_address="Arundelpet 3rd Lane, Guntur, Andhra Pradesh 522002",
            home_location=_point(16.3050, 80.4390),
        )
        db.add(patient)
        await db.flush()
        created_counts["patients"] += 1

        db.add(
            EmergencyContact(
                patient_id=patient.id,
                name="Lakshmi Prasad (Fake Contact)",
                relationship_label="Mother",
                phone="+919848000002",
                telegram_chat_id=None,
                priority_order=1,
            )
        )

    dev_res = await db.execute(select(Device).where(Device.device_uid == DEV_SIM_DEVICE_UID))
    if dev_res.scalar_one_or_none() is None:
        db.add(
            Device(
                device_uid=DEV_SIM_DEVICE_UID,
                api_key_hash=hash_device_api_key(DEV_SIM_DEVICE_KEY),
                patient_id=patient.id,
                firmware_version="sim-0.1",
                battery_pct=92,
                is_active=True,
            )
        )
        created_counts["devices"] += 1

    await db.commit()
    return created_counts


async def _main() -> None:
    async with AsyncSessionLocal() as session:
        counts = await seed_database(session)
        print(f"Guntur simulated seed complete: {counts}")


if __name__ == "__main__":
    asyncio.run(_main())
