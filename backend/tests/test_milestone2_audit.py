"""Milestone 2 Final Reliability Audit tests."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from starlette.websockets import WebSocketDisconnect

from app.api.v1 import ws as ws_module
from app.core.database import AsyncSessionLocal, engine
from app.core.security import create_access_token
from app.main import app
from app.models import (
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
from app.seed.dev_seed import DEV_SIM_DEVICE_KEY, DEV_SIM_DEVICE_UID
from app.services.watchdog import escalate_timed_out_cases
from app.services.ws_manager import ws_manager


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
async def test_audit_hospital_decline_chain_and_exhaustion():
    """Verify decline excludes hospital, notifies next, and preserves case when all decline."""
    event_id = f"audit_decline_{uuid.uuid4().hex}"
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r_alert = await client.post(
                "/api/v1/alerts/device",
                json={
                    "event_id": event_id,
                    "device_uid": DEV_SIM_DEVICE_UID,
                    "triggered_at": datetime.now(UTC).isoformat(),
                    "impact_g": 4.6,
                    "immobility_seconds": 12,
                    "vitals_is_simulated": True,
                    "gps_lat": 16.3067,
                    "gps_lng": 80.4365,
                },
                headers={"X-Device-Key": DEV_SIM_DEVICE_KEY},
            )
            assert r_alert.status_code == 201
            case_id = uuid.UUID(r_alert.json()["case_id"])

            seen_hospital_ids: list[uuid.UUID] = []
            async with AsyncSessionLocal() as db:
                total_accepting = (
                    await db.execute(
                        select(func.count(Hospital.id)).where(
                            Hospital.is_accepting_cases.is_(True),
                            Hospital.available_er_beds > 0,
                        )
                    )
                ).scalar_one()

            for step in range(total_accepting):
                async with AsyncSessionLocal() as db:
                    case = (await db.execute(select(Case).where(Case.id == case_id))).scalar_one()
                    assert case.hospital_id is not None
                    assert case.hospital_id not in seen_hospital_ids
                    seen_hospital_ids.append(case.hospital_id)

                    staff = (
                        await db.execute(
                            select(User).where(
                                User.role == UserRole.HOSPITAL,
                                User.hospital_id == case.hospital_id,
                            )
                        )
                    ).scalar_one()
                    token = create_access_token(
                        str(staff.id),
                        staff.role.value,
                        extra_claims={"hospital_id": str(staff.hospital_id)},
                    )

                r_dec = await client.post(
                    f"/api/v1/hospitals/cases/{case_id}/decline",
                    json={"reason": f"Audit decline step {step + 1}"},
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert r_dec.status_code == 200
                body = r_dec.json()
                if step < total_accepting - 1:
                    assert body["status"] == "HOSPITAL_NOTIFIED"
                    assert body["escalated_to_hospital_id"] is not None
                else:
                    # Exhausted: case must not be lost; reverts to ALERT_RECEIVED
                    assert body["status"] == "ALERT_RECEIVED"
                    assert body["escalated_to_hospital_id"] is None

            async with AsyncSessionLocal() as db:
                final_case = (await db.execute(select(Case).where(Case.id == case_id))).scalar_one()
                assert final_case.status == CaseStatus.ALERT_RECEIVED
                assert len(final_case.rejected_hospital_ids) == total_accepting
    finally:
        await _cleanup_case_by_event(event_id)


@pytest.mark.asyncio
async def test_audit_concurrent_watchdog_executions_no_double_escalation():
    """Verify two concurrent watchdog executions cannot escalate the same case twice."""
    event_id = f"audit_watchdog_{uuid.uuid4().hex}"
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r_alert = await client.post(
                "/api/v1/alerts/device",
                json={
                    "event_id": event_id,
                    "device_uid": DEV_SIM_DEVICE_UID,
                    "triggered_at": datetime.now(UTC).isoformat(),
                    "impact_g": 5.0,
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
            case.hospital_notified_at = datetime.now(UTC) - timedelta(seconds=70)
            await db.commit()

        async def _run_watchdog() -> int:
            async with AsyncSessionLocal() as session:
                return await escalate_timed_out_cases(session, timeout_seconds=60)

        counts = await asyncio.gather(_run_watchdog(), _run_watchdog())
        assert sum(counts) == 1

        async with AsyncSessionLocal() as db:
            updated = (await db.execute(select(Case).where(Case.id == case_id))).scalar_one()
            assert updated.escalation_count == 1
    finally:
        await _cleanup_case_by_event(event_id)


@pytest.mark.asyncio
async def test_audit_concurrent_event_deduplication():
    """Verify 5 simultaneous submissions with identical event_id create exactly 1 case."""
    event_id = f"audit_concurrent_dedupe_{uuid.uuid4().hex}"
    payload = {
        "event_id": event_id,
        "device_uid": DEV_SIM_DEVICE_UID,
        "triggered_at": datetime.now(UTC).isoformat(),
        "impact_g": 4.8,
        "immobility_seconds": 12,
        "vitals_is_simulated": True,
        "gps_lat": 16.3067,
        "gps_lng": 80.4365,
    }
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            responses = await asyncio.gather(
                *[
                    client.post(
                        "/api/v1/alerts/device",
                        json=payload,
                        headers={"X-Device-Key": DEV_SIM_DEVICE_KEY},
                    )
                    for _ in range(5)
                ]
            )

        status_codes = [r.status_code for r in responses]
        assert status_codes.count(201) == 1
        assert status_codes.count(200) == 4
        case_ids = {r.json()["case_id"] for r in responses}
        assert len(case_ids) == 1
        assert all(r.json()["ack_status"] == "ACKNOWLEDGED" for r in responses)

        async with AsyncSessionLocal() as db:
            count = (
                await db.execute(select(func.count(Case.id)).where(Case.source_event_id == event_id))
            ).scalar_one()
            assert count == 1
    finally:
        await _cleanup_case_by_event(event_id)


@pytest.mark.asyncio
async def test_audit_websocket_authorization_boundaries(monkeypatch):
    """Verify first-message WS auth, timeouts, inactive users, and role-scoped rooms."""
    async with AsyncSessionLocal() as db:
        patient_user = (
            await db.execute(select(User).where(User.email == "patient.demo@sim.csp.local"))
        ).scalar_one()
        patient_rec = (
            await db.execute(select(Patient).where(Patient.user_id == patient_user.id))
        ).scalar_one()
        hospital_user = (
            await db.execute(select(User).where(User.email == "er.gunturgeneral@sim.csp.local"))
        ).scalar_one()
        driver_user = (
            await db.execute(select(User).where(User.email == "driver.101@sim.csp.local"))
        ).scalar_one()
        admin_user = (
            await db.execute(select(User).where(User.email == "admin@sim.csp.local"))
        ).scalar_one()

        patient_token = create_access_token(str(patient_user.id), patient_user.role.value)
        expired_token = create_access_token(
            str(patient_user.id), patient_user.role.value, expires_minutes=-5
        )
        hospital_token = create_access_token(
            str(hospital_user.id),
            hospital_user.role.value,
            extra_claims={"hospital_id": str(hospital_user.hospital_id)},
        )
        driver_token = create_access_token(str(driver_user.id), driver_user.role.value)
        admin_token = create_access_token(str(admin_user.id), admin_user.role.value)

    monkeypatch.setattr(ws_module, "WS_AUTH_TIMEOUT_SECONDS", 0.15)

    def _run_ws_checks() -> None:
        with TestClient(app) as client:
            # 1. Invalid JWT rejected with 1008
            with client.websocket_connect("/api/v1/ws") as ws:
                ws.send_json({"type": "auth", "token": "invalid.jwt.token"})
                with pytest.raises(WebSocketDisconnect) as exc_invalid:
                    ws.receive_json()
                assert exc_invalid.value.code == 1008

            # 2. Expired JWT rejected with 1008
            with client.websocket_connect("/api/v1/ws") as ws:
                ws.send_json({"type": "auth", "token": expired_token})
                with pytest.raises(WebSocketDisconnect) as exc_expired:
                    ws.receive_json()
                assert exc_expired.value.code == 1008

            # 3. Malformed auth message (non-JSON & wrong type) rejected with 1008
            with client.websocket_connect("/api/v1/ws") as ws:
                ws.send_text("not-json")
                with pytest.raises(WebSocketDisconnect) as exc_nonjson:
                    ws.receive_json()
                assert exc_nonjson.value.code == 1008

            with client.websocket_connect("/api/v1/ws") as ws:
                ws.send_json({"type": "ping"})
                with pytest.raises(WebSocketDisconnect) as exc_badtype:
                    ws.receive_json()
                assert exc_badtype.value.code == 1008

            # 4. Missing auth / timeout rejected with 1008 & zero rooms registered
            with client.websocket_connect("/api/v1/ws") as ws:
                assert sum(len(s) for s in ws_manager._rooms.values()) == 0
                with pytest.raises(WebSocketDisconnect) as exc_timeout:
                    ws.receive_json()
                assert exc_timeout.value.code == 1008

            # 5. Valid first-message auth registers role-scoped rooms only after auth.ok
            role_checks = [
                (patient_token, f"patient:{patient_rec.id}"),
                (hospital_token, f"hospital:{hospital_user.hospital_id}"),
                (driver_token, f"driver:{driver_user.id}"),
                (admin_token, "admin:all"),
            ]
            for tok, expected_room in role_checks:
                with client.websocket_connect("/api/v1/ws") as ws:
                    assert expected_room not in ws_manager._rooms
                    ws.send_json({"type": "auth", "token": tok})
                    ack = ws.receive_json()
                    assert ack == {"event": "auth.ok"}
                    assert expected_room in ws_manager._rooms
                    ws.send_text("pong")

    await asyncio.to_thread(_run_ws_checks)
    await engine.dispose()

    # 6. Inactive user rejected with 1008
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(User).where(User.id == driver_user.id).values(is_active=False)
            )
            await db.commit()
        await engine.dispose()

        def _check_inactive() -> None:
            with TestClient(app) as client, client.websocket_connect("/api/v1/ws") as ws:
                ws.send_json({"type": "auth", "token": driver_token})
                with pytest.raises(WebSocketDisconnect) as exc_inactive:
                    ws.receive_json()
                assert exc_inactive.value.code == 1008

        await asyncio.to_thread(_check_inactive)
        await engine.dispose()
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(User).where(User.id == driver_user.id).values(is_active=True)
            )
            await db.commit()
