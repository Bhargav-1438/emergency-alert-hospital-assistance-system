"""Tests for the 4 Milestone 4 backend contract gap resolutions."""

import uuid
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import delete, select, update

from app.core.database import AsyncSessionLocal, engine
from app.core.security import create_access_token
from app.main import app
from app.models import Ambulance, AmbulanceStatus, Case, CaseEvent, User
from app.seed.dev_seed import DEV_SIM_DEVICE_KEY, DEV_SIM_DEVICE_UID


@pytest.fixture(autouse=True)
async def _dispose_engine():
    yield
    await engine.dispose()


@pytest.mark.asyncio
async def test_admin_list_endpoints_and_rbac():
    async with AsyncSessionLocal() as db:
        admin_user = (
            await db.execute(select(User).where(User.email == "admin@sim.csp.local"))
        ).scalar_one()
        patient_user = (
            await db.execute(select(User).where(User.email == "patient.demo@sim.csp.local"))
        ).scalar_one()
        admin_token = create_access_token(str(admin_user.id), admin_user.role.value)
        patient_token = create_access_token(str(patient_user.id), patient_user.role.value)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r_denied = await client.get(
            "/api/v1/admin/hospitals",
            headers={"Authorization": f"Bearer {patient_token}"},
        )
        assert r_denied.status_code == 403

        r_hosp = await client.get(
            "/api/v1/admin/hospitals",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert r_hosp.status_code == 200
        hospitals = r_hosp.json()
        assert len(hospitals) == 3
        assert all(h["is_simulated"] is True for h in hospitals)

        r_amb = await client.get(
            "/api/v1/admin/ambulances",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert r_amb.status_code == 200
        ambulances = r_amb.json()
        assert len(ambulances) == 3
        assert all(a["is_simulated"] is True for a in ambulances)

        r_cases = await client.get(
            "/api/v1/admin/cases",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert r_cases.status_code == 200
        assert isinstance(r_cases.json(), list)


@pytest.mark.asyncio
async def test_patient_device_list():
    async with AsyncSessionLocal() as db:
        patient_user = (
            await db.execute(select(User).where(User.email == "patient.demo@sim.csp.local"))
        ).scalar_one()
        patient_token = create_access_token(str(patient_user.id), patient_user.role.value)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(
            "/api/v1/devices/me",
            headers={"Authorization": f"Bearer {patient_token}"},
        )
        assert resp.status_code == 200
        devices = resp.json()
        assert any(d["device_uid"] == DEV_SIM_DEVICE_UID for d in devices)


@pytest.mark.asyncio
async def test_hospital_alerts_include_vitals_and_driver_availability_guard():
    event_id = f"test_gap34_{uuid.uuid4().hex}"
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r_alert = await client.post(
                "/api/v1/alerts/device",
                json={
                    "event_id": event_id,
                    "device_uid": DEV_SIM_DEVICE_UID,
                    "triggered_at": datetime.now(UTC).isoformat(),
                    "impact_g": 4.7,
                    "immobility_seconds": 12,
                    "heart_rate_bpm": 112,
                    "spo2_pct": 95.0,
                    "vitals_is_simulated": True,
                    "gps_lat": 16.3067,
                    "gps_lng": 80.4365,
                },
                headers={"X-Device-Key": DEV_SIM_DEVICE_KEY},
            )
            assert r_alert.status_code == 201
            case_id = uuid.UUID(r_alert.json()["case_id"])

            async with AsyncSessionLocal() as db:
                case = (await db.execute(select(Case).where(Case.id == case_id))).scalar_one()
                hosp_staff = (
                    await db.execute(
                        select(User).where(User.hospital_id == case.hospital_id)
                    )
                ).scalar_one()
                hosp_token = create_access_token(
                    str(hosp_staff.id),
                    hosp_staff.role.value,
                    extra_claims={"hospital_id": str(hosp_staff.hospital_id)},
                )

            r_alerts = await client.get(
                "/api/v1/hospitals/me/alerts",
                headers={"Authorization": f"Bearer {hosp_token}"},
            )
            assert r_alerts.status_code == 200
            matched = [a for a in r_alerts.json() if a["case_id"] == str(case_id)]
            assert len(matched) == 1
            assert matched[0]["vitals"]["heart_rate_bpm"] == 112
            assert matched[0]["vitals"]["spo2_pct"] == 95.0
            assert matched[0]["vitals"]["is_simulated"] is True

            # Hospital accepts -> ambulance assigned
            r_accept = await client.post(
                f"/api/v1/hospitals/cases/{case_id}/accept",
                headers={"Authorization": f"Bearer {hosp_token}"},
            )
            assert r_accept.status_code == 200
            amb_id = uuid.UUID(r_accept.json()["ambulance"]["id"])

            async with AsyncSessionLocal() as db:
                amb = (await db.execute(select(Ambulance).where(Ambulance.id == amb_id))).scalar_one()
                driver = (
                    await db.execute(select(User).where(User.id == amb.driver_user_id))
                ).scalar_one()
                driver_token = create_access_token(str(driver.id), driver.role.value)

            # Driver with active assignment cannot toggle to AVAILABLE or OFFLINE
            r_conflict = await client.patch(
                "/api/v1/drivers/me/status",
                json={"status": "OFFLINE"},
                headers={"Authorization": f"Bearer {driver_token}"},
            )
            assert r_conflict.status_code == 409

            # Idle driver can toggle OFFLINE -> AVAILABLE
            async with AsyncSessionLocal() as db:
                idle_driver = (
                    await db.execute(select(User).where(User.email == "driver.103@sim.csp.local"))
                ).scalar_one()
                idle_token = create_access_token(str(idle_driver.id), idle_driver.role.value)

            r_off = await client.patch(
                "/api/v1/drivers/me/status",
                json={"status": "OFFLINE"},
                headers={"Authorization": f"Bearer {idle_token}"},
            )
            assert r_off.status_code == 200
            assert r_off.json()["status"] == "OFFLINE"

            r_on = await client.patch(
                "/api/v1/drivers/me/status",
                json={"status": "AVAILABLE"},
                headers={"Authorization": f"Bearer {idle_token}"},
            )
            assert r_on.status_code == 200
            assert r_on.json()["status"] == "AVAILABLE"
    finally:
        async with AsyncSessionLocal() as db:
            res = await db.execute(select(Case).where(Case.source_event_id == event_id))
            case = res.scalar_one_or_none()
            if case is not None:
                if case.ambulance_id is not None:
                    await db.execute(
                        update(Ambulance)
                        .where(Ambulance.id == case.ambulance_id)
                        .values(status=AmbulanceStatus.AVAILABLE)
                    )
                await db.execute(delete(CaseEvent).where(CaseEvent.case_id == case.id))
                await db.execute(delete(Case).where(Case.id == case.id))
                await db.commit()
