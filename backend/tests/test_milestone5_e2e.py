"""Milestone 5 E2E QA & Simulator Reliability tests."""

import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app.core.database import AsyncSessionLocal, engine
from app.core.security import create_access_token
from app.main import app
from app.models import (
    Ambulance,
    AmbulanceStatus,
    Case,
    CaseEvent,
    User,
    UserRole,
)
from app.seed.dev_seed import DEV_SIM_DEVICE_KEY, DEV_SIM_DEVICE_UID

TOOLS_DIR = Path(__file__).resolve().parents[2] / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from wristband_sim import NonRetryableAlertError, WristbandSimulator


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
async def test_e2e_manual_sos_and_patient_cancellation():
    """Scenario 2 & 10: Manual SOS creation, hospital notification, and FALSE_ALARM cancel."""
    event_id = f"e2e_sos_cancel_{uuid.uuid4().hex}"
    transport = httpx.ASGITransport(app=app)
    try:
        async with AsyncSessionLocal() as db:
            patient_user = (
                await db.execute(select(User).where(User.email == "patient.demo@sim.csp.local"))
            ).scalar_one()
            patient_token = create_access_token(str(patient_user.id), patient_user.role.value)

        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r_sos = await client.post(
                "/api/v1/alerts/sos",
                json={
                    "event_id": event_id,
                    "lat": 16.3067,
                    "lng": 80.4365,
                    "notes": "E2E QA manual SOS test",
                },
                headers={"Authorization": f"Bearer {patient_token}"},
            )
            assert r_sos.status_code == 201
            sos_body = r_sos.json()
            assert sos_body["ack_status"] == "ACKNOWLEDGED"
            assert sos_body["trigger_type"] == "MANUAL_SOS"
            assert sos_body["case_status"] == "HOSPITAL_NOTIFIED"
            case_id = sos_body["case_id"]

            r_cancel = await client.post(
                f"/api/v1/cases/{case_id}/cancel",
                headers={"Authorization": f"Bearer {patient_token}"},
            )
            assert r_cancel.status_code == 200
            assert r_cancel.json()["status"] == "FALSE_ALARM"
    finally:
        await _cleanup_case_by_event(event_id)


@pytest.mark.asyncio
async def test_e2e_no_ambulance_available_escalates_visibly():
    """Scenario 7: Accepting a case when all ambulances are OFFLINE logs & warns visibly."""
    event_id = f"e2e_no_amb_{uuid.uuid4().hex}"
    transport = httpx.ASGITransport(app=app)
    try:
        async with AsyncSessionLocal() as db:
            # Temporarily mark all simulated ambulances OFFLINE
            await db.execute(update(Ambulance).values(status=AmbulanceStatus.OFFLINE))
            await db.commit()

        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r_alert = await client.post(
                "/api/v1/alerts/device",
                json={
                    "event_id": event_id,
                    "device_uid": DEV_SIM_DEVICE_UID,
                    "triggered_at": datetime.now(UTC).isoformat(),
                    "impact_g": 4.5,
                    "immobility_seconds": 12,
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
                    await db.execute(select(User).where(User.hospital_id == case.hospital_id))
                ).scalar_one()
                hosp_token = create_access_token(
                    str(hosp_staff.id),
                    hosp_staff.role.value,
                    extra_claims={"hospital_id": str(hosp_staff.hospital_id)},
                )

            r_accept = await client.post(
                f"/api/v1/hospitals/cases/{case_id}/accept",
                headers={"Authorization": f"Bearer {hosp_token}"},
            )
            assert r_accept.status_code == 200
            body = r_accept.json()
            assert body["status"] == "HOSPITAL_ACCEPTED"
            assert body["ambulance"] is None
            assert body["dispatch_warning"] is not None
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(update(Ambulance).values(status=AmbulanceStatus.AVAILABLE))
            await db.commit()
        await _cleanup_case_by_event(event_id)


@pytest.mark.asyncio
async def test_e2e_cross_role_rbac_boundaries():
    """Scenario 13: Enforce strict RBAC across patient, hospital, driver, and admin."""
    async with AsyncSessionLocal() as db:
        patient_u = (
            await db.execute(select(User).where(User.email == "patient.demo@sim.csp.local"))
        ).scalar_one()
        hospital_u = (
            await db.execute(select(User).where(User.email == "er.gunturgeneral@sim.csp.local"))
        ).scalar_one()
        driver_u = (
            await db.execute(select(User).where(User.email == "driver.101@sim.csp.local"))
        ).scalar_one()

        pat_tok = create_access_token(str(patient_u.id), UserRole.PATIENT.value)
        hosp_tok = create_access_token(
            str(hospital_u.id),
            UserRole.HOSPITAL.value,
            extra_claims={"hospital_id": str(hospital_u.hospital_id)},
        )
        drv_tok = create_access_token(str(driver_u.id), UserRole.DRIVER.value)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        assert (
            await client.get(
                "/api/v1/hospitals/me/alerts", headers={"Authorization": f"Bearer {pat_tok}"}
            )
        ).status_code == 403
        assert (
            await client.get(
                "/api/v1/admin/cases", headers={"Authorization": f"Bearer {drv_tok}"}
            )
        ).status_code == 403
        assert (
            await client.get(
                "/api/v1/drivers/me/assignment", headers={"Authorization": f"Bearer {hosp_tok}"}
            )
        ).status_code == 403
        assert (
            await client.get(
                "/api/v1/devices/me", headers={"Authorization": f"Bearer {hosp_tok}"}
            )
        ).status_code == 403


def test_e2e_websocket_live_broadcast_and_reconnect():
    """Scenario 12: Verify first-message WS auth, auth.ok, and reconnect cleanly."""
    with TestClient(app) as client:
        r_login = client.post(
            "/api/v1/auth/login",
            json={"email": "admin@sim.csp.local", "password": "DevPassword!123"},
        )
        assert r_login.status_code == 200
        token = r_login.json()["access_token"]

        with client.websocket_connect("/api/v1/ws") as ws1:
            ws1.send_json({"type": "auth", "token": token})
            assert ws1.receive_json() == {"event": "auth.ok"}
            ws1.send_text("pong")

        # Reconnect after disconnect
        with client.websocket_connect("/api/v1/ws") as ws2:
            ws2.send_json({"type": "auth", "token": token})
            assert ws2.receive_json() == {"event": "auth.ok"}
            ws2.send_text("pong")


@pytest.mark.asyncio
async def test_simulator_retryable_503_vs_non_retryable_4xx():
    """Verify simulator retries 503 until ACKNOWLEDGED and fails fast on 401/422."""
    # 1. Retryable 503 followed by 201 ACKNOWLEDGED
    mock_client_retry = AsyncMock(spec=httpx.AsyncClient)
    mock_client_retry.post.side_effect = [
        httpx.Response(503, request=httpx.Request("POST", "http://test/api/v1/alerts/device")),
        httpx.Response(
            201,
            request=httpx.Request("POST", "http://test/api/v1/alerts/device"),
            json={"ack_status": "ACKNOWLEDGED", "case_id": str(uuid.uuid4())},
        ),
    ]
    sim_retry = WristbandSimulator(
        base_url="http://test",
        device_uid="WB-TEST",
        device_api_key="key",
        client=mock_client_retry,
    )
    sim_retry.queue_emergency_alert(event_id="evt_retry_503")
    acks = await sim_retry.flush_alert_queue(max_retries=3, retry_delay=0.01)
    assert len(acks) == 1
    assert mock_client_retry.post.call_count == 2
    assert sim_retry.pending_queue == []

    # 2. Non-retryable 401 -> fails fast on attempt 1 (no wasted retries)
    mock_client_401 = AsyncMock(spec=httpx.AsyncClient)
    mock_client_401.post.return_value = httpx.Response(
        401,
        request=httpx.Request("POST", "http://test/api/v1/alerts/device"),
        json={"error": {"code": "HTTP_401", "message": "Invalid device credentials."}},
    )
    sim_401 = WristbandSimulator(
        base_url="http://test",
        device_uid="WB-TEST",
        device_api_key="bad_key",
        client=mock_client_401,
    )
    sim_401.queue_emergency_alert(event_id="evt_401")
    with pytest.raises(NonRetryableAlertError) as exc_info:
        await sim_401.flush_alert_queue(max_retries=3, retry_delay=0.01)
    assert exc_info.value.status_code == 401
    assert mock_client_401.post.call_count == 1
    assert len(sim_401.pending_queue) == 1

    # 3. Non-retryable 422 -> fails fast on attempt 1
    mock_client_422 = AsyncMock(spec=httpx.AsyncClient)
    mock_client_422.post.return_value = httpx.Response(
        422,
        request=httpx.Request("POST", "http://test/api/v1/alerts/device"),
        json={"error": {"code": "VALIDATION_ERROR", "message": "Invalid coordinates"}},
    )
    sim_422 = WristbandSimulator(
        base_url="http://test",
        device_uid="WB-TEST",
        device_api_key="key",
        client=mock_client_422,
    )
    sim_422.queue_emergency_alert(event_id="evt_422")
    with pytest.raises(NonRetryableAlertError) as exc_info_422:
        await sim_422.flush_alert_queue(max_retries=3, retry_delay=0.01)
    assert exc_info_422.value.status_code == 422
    assert mock_client_422.post.call_count == 1


@pytest.mark.asyncio
async def test_e2e_patient_mediated_wristband_simulation():
    """Patient-authenticated wristband simulation uses real ingest_device_alert contract without X-Device-Key."""
    event_id = f"e2e_sim_mediated_{uuid.uuid4().hex}"
    transport = httpx.ASGITransport(app=app)
    try:
        async with AsyncSessionLocal() as db:
            patient_user = (
                await db.execute(select(User).where(User.email == "patient.demo@sim.csp.local"))
            ).scalar_one()
            patient_token = create_access_token(str(patient_user.id), patient_user.role.value)

        headers = {"Authorization": f"Bearer {patient_token}"}
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r_tel = await client.post(
                f"/api/v1/devices/{DEV_SIM_DEVICE_UID}/simulate-telemetry",
                json={
                    "recorded_at": datetime.now(UTC).isoformat(),
                    "accel_magnitude_g": 4.9,
                    "is_immobile": False,
                    "heart_rate_bpm": 135,
                    "spo2_pct": 98.0,
                    "vitals_is_simulated": True,
                    "gps_lat": 16.3067,
                    "gps_lng": 80.4365,
                    "battery_pct": 88,
                },
                headers=headers,
            )
            assert r_tel.status_code == 202
            assert r_tel.json()["vitals_is_simulated"] is True

            payload = {
                "event_id": event_id,
                "triggered_at": datetime.now(UTC).isoformat(),
                "impact_g": 4.9,
                "immobility_seconds": 4,
                "heart_rate_bpm": 135,
                "spo2_pct": 98.0,
                "gps_lat": 16.3067,
                "gps_lng": 80.4365,
            }
            r_alert = await client.post(
                f"/api/v1/devices/{DEV_SIM_DEVICE_UID}/simulate-alert",
                json=payload,
                headers=headers,
            )
            assert r_alert.status_code == 201
            body = r_alert.json()
            assert body["ack_status"] == "ACKNOWLEDGED"
            assert body["deduplicated"] is False
            assert body["trigger_type"] == "WRISTBAND_IMPACT"

            r_dup = await client.post(
                f"/api/v1/devices/{DEV_SIM_DEVICE_UID}/simulate-alert",
                json=payload,
                headers=headers,
            )
            assert r_dup.status_code == 200
            assert r_dup.json()["deduplicated"] is True
            assert r_dup.json()["case_id"] == body["case_id"]
    finally:
        await _cleanup_case_by_event(event_id)
