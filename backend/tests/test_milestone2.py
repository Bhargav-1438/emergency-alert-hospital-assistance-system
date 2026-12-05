"""Milestone 2 integration tests: alerts, auth, deduplication, PostGIS dispatch, and watchdog."""

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import delete, select, update

from app.core.database import AsyncSessionLocal, engine
from app.core.security import create_access_token
from app.main import app
from app.models import (
    Ambulance,
    AmbulanceStatus,
    Case,
    CaseEvent,
    Device,
    Hospital,
    LocationSource,
    Patient,
    PatientLocation,
    User,
)
from app.seed.dev_seed import DEV_SIM_DEVICE_KEY, DEV_SIM_DEVICE_UID
from app.services.alert_engine import resolve_patient_location
from app.services.dispatch_engine import find_nearest_hospital, make_wkt_point
from app.services.watchdog import escalate_timed_out_cases


async def _cleanup_case_by_event(event_id: str) -> None:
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


@pytest.fixture(autouse=True)
async def _dispose_engine():
    yield
    await engine.dispose()


@pytest.mark.asyncio
async def test_invalid_device_authentication():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {
            "event_id": f"test_auth_{uuid.uuid4().hex}",
            "device_uid": DEV_SIM_DEVICE_UID,
            "triggered_at": datetime.now(UTC).isoformat(),
            "impact_g": 4.2,
            "immobility_seconds": 12,
            "vitals_is_simulated": True,
            "gps_lat": 16.3067,
            "gps_lng": 80.4365,
        }
        # Missing X-Device-Key
        r1 = await client.post("/api/v1/alerts/device", json=payload)
        assert r1.status_code == 401

        # Wrong X-Device-Key
        r2 = await client.post(
            "/api/v1/alerts/device",
            json=payload,
            headers={"X-Device-Key": "wrong_key"},
        )
        assert r2.status_code == 401

        # Unknown device_uid
        bad_payload = {**payload, "device_uid": "UNKNOWN-DEVICE"}
        r3 = await client.post(
            "/api/v1/alerts/device",
            json=bad_payload,
            headers={"X-Device-Key": DEV_SIM_DEVICE_KEY},
        )
        assert r3.status_code == 401


@pytest.mark.asyncio
async def test_normal_alert_and_duplicate_deduplication():
    event_id = f"test_dedupe_{uuid.uuid4().hex}"
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            payload = {
                "event_id": event_id,
                "device_uid": DEV_SIM_DEVICE_UID,
                "triggered_at": datetime.now(UTC).isoformat(),
                "impact_g": 5.1,
                "immobility_seconds": 15,
                "heart_rate_bpm": None,
                "spo2_pct": None,
                "vitals_is_simulated": True,
                "gps_lat": 16.3067,
                "gps_lng": 80.4365,
            }
            r1 = await client.post(
                "/api/v1/alerts/device",
                json=payload,
                headers={"X-Device-Key": DEV_SIM_DEVICE_KEY},
            )
            assert r1.status_code == 201
            b1 = r1.json()
            assert b1["ack_status"] == "ACKNOWLEDGED"
            assert b1["deduplicated"] is False
            assert b1["case_status"] == "HOSPITAL_NOTIFIED"
            assert b1["location_source"] == "WRISTBAND_GPS"

            # Retry with identical event_id -> 200 OK, deduplicated=True, same case_id
            r2 = await client.post(
                "/api/v1/alerts/device",
                json=payload,
                headers={"X-Device-Key": DEV_SIM_DEVICE_KEY},
            )
            assert r2.status_code == 200
            b2 = r2.json()
            assert b2["ack_status"] == "ACKNOWLEDGED"
            assert b2["deduplicated"] is True
            assert b2["case_id"] == b1["case_id"]

            # Device active-case status sync
            r3 = await client.get(
                f"/api/v1/devices/{DEV_SIM_DEVICE_UID}/active-case",
                headers={"X-Device-Key": DEV_SIM_DEVICE_KEY},
            )
            assert r3.status_code == 200
            b3 = r3.json()
            assert b3["has_active_case"] is True
            assert b3["case_id"] == b1["case_id"]
            assert b3["hospital_is_simulated"] is True

        async with AsyncSessionLocal() as db:
            events = (
                await db.execute(
                    select(CaseEvent).where(CaseEvent.case_id == uuid.UUID(b1["case_id"]))
                )
            ).scalars().all()
            assert [e.to_status for e in events] == ["ALERT_RECEIVED", "HOSPITAL_NOTIFIED"]
    finally:
        await _cleanup_case_by_event(event_id)


@pytest.mark.asyncio
async def test_missing_location_and_fallback_priority():
    async with AsyncSessionLocal() as db:
        # Synthetic unstored patient with no home_location and no PWA location -> 422
        fake_patient = Patient(id=uuid.uuid4(), user_id=uuid.uuid4(), home_location=None)
        with pytest.raises(Exception) as exc_info:
            await resolve_patient_location(
                db, fake_patient, None, None, LocationSource.WRISTBAND_GPS
            )
        assert exc_info.value.status_code == 422

        # Seeded patient with no wristband GPS and no PWA row falls back to HOME_ADDRESS
        dev = (
            await db.execute(select(Device).where(Device.device_uid == DEV_SIM_DEVICE_UID))
        ).scalar_one()
        pat = (await db.execute(select(Patient).where(Patient.id == dev.patient_id))).scalar_one()
        lat, lng, src = await resolve_patient_location(
            db, pat, None, None, LocationSource.WRISTBAND_GPS
        )
        assert src == LocationSource.HOME_ADDRESS
        assert 16.29 <= lat <= 16.32 and 80.42 <= lng <= 80.46

        # Adding a PWA location overrides HOME_ADDRESS with PWA_LAST_KNOWN
        pwa_loc = PatientLocation(
            patient_id=pat.id,
            location=make_wkt_point(16.3100, 80.4300),
            accuracy_m=12.0,
        )
        db.add(pwa_loc)
        await db.flush()
        try:
            lat2, lng2, src2 = await resolve_patient_location(
                db, pat, None, None, LocationSource.WRISTBAND_GPS
            )
            assert src2 == LocationSource.PWA_LAST_KNOWN
            assert abs(lat2 - 16.3100) < 0.001
            assert abs(lng2 - 80.4300) < 0.001
        finally:
            await db.rollback()


@pytest.mark.asyncio
async def test_no_available_hospital_returns_none_and_stays_alert_received():
    async with AsyncSessionLocal() as db:
        all_hospitals = (await db.execute(select(Hospital))).scalars().all()
        all_ids = [str(h.id) for h in all_hospitals]
        selected = await find_nearest_hospital(db, 16.3067, 80.4365, excluded_hospital_ids=all_ids)
        assert selected is None


@pytest.mark.asyncio
async def test_hospital_acceptance_and_timeout_escalation():
    event_id = f"test_accept_esc_{uuid.uuid4().hex}"
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Trigger alert near Guntur General Emergency Center (16.3067, 80.4365)
            r_alert = await client.post(
                "/api/v1/alerts/device",
                json={
                    "event_id": event_id,
                    "device_uid": DEV_SIM_DEVICE_UID,
                    "triggered_at": datetime.now(UTC).isoformat(),
                    "impact_g": 4.9,
                    "immobility_seconds": 14,
                    "vitals_is_simulated": True,
                    "gps_lat": 16.3067,
                    "gps_lng": 80.4365,
                },
                headers={"X-Device-Key": DEV_SIM_DEVICE_KEY},
            )
            assert r_alert.status_code == 201
            case_id = uuid.UUID(r_alert.json()["case_id"])

            # 2. Simulate 65-second timeout -> watchdog escalates to next nearest hospital
            async with AsyncSessionLocal() as db:
                case = (await db.execute(select(Case).where(Case.id == case_id))).scalar_one()
                first_hospital_id = case.hospital_id
                case.hospital_notified_at = datetime.now(UTC) - timedelta(seconds=65)
                await db.commit()

                escalated_count = await escalate_timed_out_cases(db, timeout_seconds=60)
                assert escalated_count >= 1

                # Immediate re-run must NOT double-escalate the same case
                escalated_again = await escalate_timed_out_cases(db, timeout_seconds=60)
                assert escalated_again == 0

                await db.refresh(case)
                assert case.escalation_count == 1
                assert case.hospital_id != first_hospital_id
                assert str(first_hospital_id) in case.rejected_hospital_ids
                second_hospital_id = case.hospital_id

                hosp_staff = (
                    await db.execute(
                        select(User).where(User.hospital_id == second_hospital_id)
                    )
                ).scalar_one()
                hosp_token = create_access_token(
                    str(hosp_staff.id),
                    hosp_staff.role.value,
                    extra_claims={"hospital_id": str(hosp_staff.hospital_id)},
                )

            # 3. Second hospital accepts -> auto-dispatches nearest AVAILABLE ambulance
            r_accept = await client.post(
                f"/api/v1/hospitals/cases/{case_id}/accept",
                headers={"Authorization": f"Bearer {hosp_token}"},
            )
            assert r_accept.status_code == 200
            accept_body = r_accept.json()
            assert accept_body["status"] == "AMBULANCE_ASSIGNED"
            assert accept_body["ambulance"] is not None
            assert accept_body["ambulance"]["status"] == "DISPATCHED"
            assert accept_body["ambulance"]["is_simulated"] is True
    finally:
        await _cleanup_case_by_event(event_id)
