"""Milestone 3 tests: driver ops, tracking, routing, expenses, Telegram, and simulator."""

import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch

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
    CaseExpense,
    DeviceTelemetry,
    PatientLocation,
    User,
    UserRole,
)
from app.seed.dev_seed import DEV_SIM_DEVICE_KEY, DEV_SIM_DEVICE_UID
from app.services.osrm_client import calculate_route_and_eta
from app.services.telegram_client import send_telegram_message

# Allow importing tools/wristband_sim.py
TOOLS_DIR = Path(__file__).resolve().parents[2] / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from wristband_sim import WristbandSimulator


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
            await db.execute(delete(CaseExpense).where(CaseExpense.case_id == case.id))
            await db.execute(delete(CaseEvent).where(CaseEvent.case_id == case.id))
            await db.execute(delete(Case).where(Case.id == case.id))
            await db.commit()


@pytest.fixture(autouse=True)
async def _dispose_engine():
    yield
    await engine.dispose()


@pytest.mark.asyncio
async def test_osrm_success_and_haversine_fallback():
    mock_ok_resp = httpx.Response(
        200,
        request=httpx.Request("GET", "https://router.project-osrm.org/route/v1/driving/test"),
        json={
            "code": "Ok",
            "routes": [
                {
                    "distance": 1850.5,
                    "duration": 240.0,
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[80.4402, 16.3095], [80.4365, 16.3067]],
                    },
                }
            ],
        },
    )
    with patch("app.services.osrm_client.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.get.return_value = mock_ok_resp
        mock_client_cls.return_value.__aenter__.return_value = mock_client

        res = await calculate_route_and_eta(16.3095, 80.4402, 16.3067, 80.4365)
        assert res.route_source == "OSRM"
        assert res.is_simulated_eta is False
        assert res.distance_meters == 1850.5
        assert res.geometry_geojson["type"] == "LineString"

    # Simulate OSRM outage -> Haversine fallback
    with patch("app.services.osrm_client.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.get.side_effect = httpx.ConnectError("OSRM unreachable")
        mock_client_cls.return_value.__aenter__.return_value = mock_client

        fallback = await calculate_route_and_eta(16.3095, 80.4402, 16.3067, 80.4365)
        assert fallback.route_source == "HAVERSINE_FALLBACK"
        assert fallback.is_simulated_eta is True
        assert fallback.distance_meters > 0
        assert fallback.geometry_geojson["type"] == "LineString"


@pytest.mark.asyncio
async def test_telegram_success_and_failure_graceful(monkeypatch):
    monkeypatch.setenv("TELEGRAM_DRY_RUN", "false")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:TEST_FAKE_TOKEN")
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        ok_resp = httpx.Response(
            200,
            request=httpx.Request("POST", "https://api.telegram.org/bot123456:TEST_FAKE_TOKEN/sendMessage"),
            json={"ok": True, "result": {"message_id": 1}},
        )
        with patch("app.services.telegram_client.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.post.return_value = ok_resp
            mock_client_cls.return_value.__aenter__.return_value = mock_client

            res_ok = await send_telegram_message("999000111", "Test alert")
            assert res_ok.status == "DELIVERED"

        with patch("app.services.telegram_client.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.post.side_effect = httpx.TimeoutException("Timed out")
            mock_client_cls.return_value.__aenter__.return_value = mock_client

            res_fail = await send_telegram_message("999000111", "Test alert")
            assert res_fail.status == "FAILED"
            assert res_fail.detail is not None
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_driver_ops_tracking_events_and_expenses_e2e():
    event_id = f"test_m3_e2e_{uuid.uuid4().hex}"
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Submit wristband alert
            r_alert = await client.post(
                "/api/v1/alerts/device",
                json={
                    "event_id": event_id,
                    "device_uid": DEV_SIM_DEVICE_UID,
                    "triggered_at": datetime.now(UTC).isoformat(),
                    "impact_g": 4.9,
                    "immobility_seconds": 15,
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
                        select(User).where(
                            User.role == UserRole.HOSPITAL,
                            User.hospital_id == case.hospital_id,
                        )
                    )
                ).scalar_one()
                patient_user = (
                    await db.execute(select(User).where(User.email == "patient.demo@sim.csp.local"))
                ).scalar_one()
                other_driver = (
                    await db.execute(select(User).where(User.email == "driver.103@sim.csp.local"))
                ).scalar_one()

                hosp_token = create_access_token(
                    str(hosp_staff.id),
                    hosp_staff.role.value,
                    extra_claims={"hospital_id": str(hosp_staff.hospital_id)},
                )
                patient_token = create_access_token(str(patient_user.id), patient_user.role.value)
                other_driver_token = create_access_token(
                    str(other_driver.id), other_driver.role.value
                )

            # 2. Hospital accepts -> ambulance assigned
            r_accept = await client.post(
                f"/api/v1/hospitals/cases/{case_id}/accept",
                headers={"Authorization": f"Bearer {hosp_token}"},
            )
            assert r_accept.status_code == 200
            amb_id = uuid.UUID(r_accept.json()["ambulance"]["id"])

            async with AsyncSessionLocal() as db:
                amb = (await db.execute(select(Ambulance).where(Ambulance.id == amb_id))).scalar_one()
                assigned_driver = (
                    await db.execute(select(User).where(User.id == amb.driver_user_id))
                ).scalar_one()
                driver_token = create_access_token(
                    str(assigned_driver.id), assigned_driver.role.value
                )

            # 3. Driver authorization checks
            r_forbidden = await client.get(
                "/api/v1/drivers/me/assignment",
                headers={"Authorization": f"Bearer {patient_token}"},
            )
            assert r_forbidden.status_code == 403

            r_other_drv = await client.patch(
                f"/api/v1/drivers/me/cases/{case_id}/status",
                json={"status": "EN_ROUTE"},
                headers={"Authorization": f"Bearer {other_driver_token}"},
            )
            assert r_other_drv.status_code == 403

            # 4. Assigned driver retrieves assignment + route
            r_assign = await client.get(
                "/api/v1/drivers/me/assignment",
                headers={"Authorization": f"Bearer {driver_token}"},
            )
            assert r_assign.status_code == 200
            assert r_assign.json()["has_assignment"] is True
            assert r_assign.json()["ambulance_is_simulated"] is True

            # 5. Driver updates live GPS & advances EN_ROUTE -> ARRIVED -> AT_HOSPITAL
            r_loc = await client.post(
                "/api/v1/drivers/me/location",
                json={"lat": 16.3080, "lng": 80.4380, "speed_kmh": 38.0, "is_simulated": True},
                headers={"Authorization": f"Bearer {driver_token}"},
            )
            assert r_loc.status_code == 200
            assert r_loc.json()["is_simulated"] is True

            for next_status in ("EN_ROUTE", "ARRIVED", "AT_HOSPITAL"):
                r_st = await client.patch(
                    f"/api/v1/drivers/me/cases/{case_id}/status",
                    json={"status": next_status},
                    headers={"Authorization": f"Bearer {driver_token}"},
                )
                assert r_st.status_code == 200
                assert r_st.json()["status"] == next_status

            # 6. Case tracking & event history authorization
            r_case = await client.get(
                f"/api/v1/cases/{case_id}",
                headers={"Authorization": f"Bearer {patient_token}"},
            )
            assert r_case.status_code == 200
            assert r_case.json()["status"] == "AT_HOSPITAL"

            r_events = await client.get(
                f"/api/v1/cases/{case_id}/events",
                headers={"Authorization": f"Bearer {patient_token}"},
            )
            assert r_events.status_code == 200
            statuses = [e["to_status"] for e in r_events.json()]
            assert statuses == [
                "ALERT_RECEIVED",
                "HOSPITAL_NOTIFIED",
                "HOSPITAL_ACCEPTED",
                "AMBULANCE_ASSIGNED",
                "EN_ROUTE",
                "ARRIVED",
                "AT_HOSPITAL",
            ]

            # Unauthorized driver cannot view case
            r_unauth_case = await client.get(
                f"/api/v1/cases/{case_id}",
                headers={"Authorization": f"Bearer {other_driver_token}"},
            )
            assert r_unauth_case.status_code == 403

            # 7. Expenses: validation, creation (INR), patient read, driver denied
            r_bad_exp = await client.post(
                f"/api/v1/cases/{case_id}/expenses",
                json={"category": "AMBULANCE", "description": "Bad", "amount_cents": -100},
                headers={"Authorization": f"Bearer {hosp_token}"},
            )
            assert r_bad_exp.status_code == 422

            r_exp = await client.post(
                f"/api/v1/cases/{case_id}/expenses",
                json={
                    "category": "EMERGENCY_TRIAGE",
                    "description": "Emergency trauma stabilization",
                    "amount_cents": 150000,
                },
                headers={"Authorization": f"Bearer {hosp_token}"},
            )
            assert r_exp.status_code == 201
            assert r_exp.json()["currency"] == "INR"

            r_list_exp = await client.get(
                f"/api/v1/cases/{case_id}/expenses",
                headers={"Authorization": f"Bearer {patient_token}"},
            )
            assert r_list_exp.status_code == 200
            assert len(r_list_exp.json()) == 1

            r_drv_exp = await client.get(
                f"/api/v1/cases/{case_id}/expenses",
                headers={"Authorization": f"Bearer {driver_token}"},
            )
            assert r_drv_exp.status_code == 403

            # 8. Hospital closes case -> frees ambulance back to AVAILABLE
            r_close = await client.patch(
                f"/api/v1/hospitals/cases/{case_id}/status",
                json={"status": "CLOSED", "notes": "Patient discharged safely."},
                headers={"Authorization": f"Bearer {hosp_token}"},
            )
            assert r_close.status_code == 200
            assert r_close.json()["status"] == "CLOSED"
    finally:
        await _cleanup_case_by_event(event_id)


@pytest.mark.asyncio
async def test_wristband_simulator_and_patient_location():
    event_id = f"test_sim_{uuid.uuid4().hex}"
    transport = httpx.ASGITransport(app=app)
    loc_id = None
    try:
        async with AsyncSessionLocal() as db:
            patient_user = (
                await db.execute(select(User).where(User.email == "patient.demo@sim.csp.local"))
            ).scalar_one()
            patient_token = create_access_token(str(patient_user.id), patient_user.role.value)

        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            sim = WristbandSimulator(
                base_url="http://test",
                device_uid=DEV_SIM_DEVICE_UID,
                device_api_key=DEV_SIM_DEVICE_KEY,
                client=client,
            )
            telem = await sim.send_telemetry(heart_rate_bpm=78, spo2_pct=98.0)
            assert telem["status"] == "RECORDED"
            assert telem["vitals_is_simulated"] is True

            loc_resp = await sim.update_patient_pwa_location(
                patient_jwt=patient_token,
                lat=16.3072,
                lng=80.4371,
            )
            loc_id = loc_resp["id"]

            sim.queue_emergency_alert(event_id=event_id, gps_lat=16.3067, gps_lng=80.4365)
            acks = await sim.flush_alert_queue()
            assert len(acks) == 1
            assert acks[0]["ack_status"] == "ACKNOWLEDGED"
            assert sim.pending_queue == []

            active = await sim.sync_active_case()
            assert active["has_active_case"] is True
            assert active["case_id"] == acks[0]["case_id"]
    finally:
        await _cleanup_case_by_event(event_id)
        if loc_id is not None:
            async with AsyncSessionLocal() as db:
                await db.execute(delete(PatientLocation).where(PatientLocation.id == loc_id))
                await db.execute(
                    delete(DeviceTelemetry).where(DeviceTelemetry.heart_rate_bpm == 78)
                )
                await db.commit()
