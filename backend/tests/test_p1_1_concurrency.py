"""P1-1 PostgreSQL concurrency tests for ambulance dispatch, driver ops, and case transitions."""

import asyncio
import uuid
from datetime import UTC, datetime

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
    User,
    UserRole,
)
from app.seed.dev_seed import DEV_SIM_DEVICE_KEY, DEV_SIM_DEVICE_UID


async def _snapshot_ambulance_statuses() -> dict[uuid.UUID, AmbulanceStatus]:
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(Ambulance.id, Ambulance.status))).all()
        return {amb_id: amb_status for amb_id, amb_status in rows}


async def _safe_cleanup(
    event_ids: list[str],
    original_statuses: dict[uuid.UUID, AmbulanceStatus],
) -> None:
    async with AsyncSessionLocal() as db:
        for eid in event_ids:
            res = await db.execute(select(Case).where(Case.source_event_id == eid))
            case = res.scalar_one_or_none()
            if case is not None:
                await db.execute(delete(CaseEvent).where(CaseEvent.case_id == case.id))
                await db.execute(delete(Case).where(Case.id == case.id))
        for amb_id, orig_status in original_statuses.items():
            await db.execute(
                update(Ambulance).where(Ambulance.id == amb_id).values(status=orig_status)
            )
        await db.commit()


@pytest.fixture(autouse=True)
async def _dispose_engine():
    yield
    await engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_two_cases_competing_for_single_available_ambulance():
    """Two simultaneous hospital accepts with 1 AVAILABLE ambulance never double-assign it."""
    eid1 = f"p1_1_amb1_{uuid.uuid4().hex}"
    eid2 = f"p1_1_amb2_{uuid.uuid4().hex}"
    original_statuses = await _snapshot_ambulance_statuses()
    transport = httpx.ASGITransport(app=app)
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(Ambulance)
                .where(Ambulance.vehicle_number != "AP07-SIM-101")
                .values(status=AmbulanceStatus.OFFLINE)
            )
            await db.execute(
                update(Ambulance)
                .where(Ambulance.vehicle_number == "AP07-SIM-101")
                .values(status=AmbulanceStatus.AVAILABLE)
            )
            patient_u = (
                await db.execute(select(User).where(User.email == "patient.demo@sim.csp.local"))
            ).scalar_one()
            pat_tok = create_access_token(str(patient_u.id), UserRole.PATIENT.value)
            await db.commit()

        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.post(
                "/api/v1/alerts/device",
                json={
                    "event_id": eid1,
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
            r2 = await client.post(
                "/api/v1/alerts/sos",
                json={"event_id": eid2, "lat": 16.3021, "lng": 80.4428},
                headers={"Authorization": f"Bearer {pat_tok}"},
            )
            assert r1.status_code == 201 and r2.status_code == 201
            c1_id = uuid.UUID(r1.json()["case_id"])
            c2_id = uuid.UUID(r2.json()["case_id"])

            async with AsyncSessionLocal() as db:
                c1 = (await db.execute(select(Case).where(Case.id == c1_id))).scalar_one()
                c2 = (await db.execute(select(Case).where(Case.id == c2_id))).scalar_one()
                u1 = (
                    await db.execute(select(User).where(User.hospital_id == c1.hospital_id))
                ).scalar_one()
                u2 = (
                    await db.execute(select(User).where(User.hospital_id == c2.hospital_id))
                ).scalar_one()
                t1 = create_access_token(
                    str(u1.id), u1.role.value, extra_claims={"hospital_id": str(u1.hospital_id)}
                )
                t2 = create_access_token(
                    str(u2.id), u2.role.value, extra_claims={"hospital_id": str(u2.hospital_id)}
                )

            res1, res2 = await asyncio.gather(
                client.post(
                    f"/api/v1/hospitals/cases/{c1_id}/accept",
                    headers={"Authorization": f"Bearer {t1}"},
                ),
                client.post(
                    f"/api/v1/hospitals/cases/{c2_id}/accept",
                    headers={"Authorization": f"Bearer {t2}"},
                ),
            )
            assert res1.status_code == 200 and res2.status_code == 200
            bodies = [res1.json(), res2.json()]
            assigned = [b for b in bodies if b["ambulance"] is not None]
            unassigned = [b for b in bodies if b["ambulance"] is None]
            assert len(assigned) == 1
            assert len(unassigned) == 1
            assert assigned[0]["status"] == "AMBULANCE_ASSIGNED"
            assert unassigned[0]["status"] == "HOSPITAL_ACCEPTED"
            assert unassigned[0]["dispatch_warning"] is not None
    finally:
        await _safe_cleanup([eid1, eid2], original_statuses)


@pytest.mark.asyncio
async def test_concurrent_duplicate_hospital_accept_same_case():
    """Two simultaneous hospital accept requests on one case yield 1x200 and 1x409."""
    eid = f"p1_1_dup_acc_{uuid.uuid4().hex}"
    original_statuses = await _snapshot_ambulance_statuses()
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.post(
                "/api/v1/alerts/device",
                json={
                    "event_id": eid,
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
            assert r.status_code == 201
            case_id = uuid.UUID(r.json()["case_id"])

            async with AsyncSessionLocal() as db:
                case = (await db.execute(select(Case).where(Case.id == case_id))).scalar_one()
                staff = (
                    await db.execute(select(User).where(User.hospital_id == case.hospital_id))
                ).scalar_one()
                tok = create_access_token(
                    str(staff.id),
                    staff.role.value,
                    extra_claims={"hospital_id": str(staff.hospital_id)},
                )

            r_a, r_b = await asyncio.gather(
                client.post(
                    f"/api/v1/hospitals/cases/{case_id}/accept",
                    headers={"Authorization": f"Bearer {tok}"},
                ),
                client.post(
                    f"/api/v1/hospitals/cases/{case_id}/accept",
                    headers={"Authorization": f"Bearer {tok}"},
                ),
            )
            assert sorted([r_a.status_code, r_b.status_code]) == [200, 409]
    finally:
        await _safe_cleanup([eid], original_statuses)


@pytest.mark.asyncio
async def test_concurrent_hospital_accept_vs_patient_cancel():
    """Racing hospital accept and patient cancel serialize cleanly with zero leaked ambulances."""
    eid = f"p1_1_acc_cancel_{uuid.uuid4().hex}"
    original_statuses = await _snapshot_ambulance_statuses()
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.post(
                "/api/v1/alerts/device",
                json={
                    "event_id": eid,
                    "device_uid": DEV_SIM_DEVICE_UID,
                    "triggered_at": datetime.now(UTC).isoformat(),
                    "impact_g": 4.7,
                    "immobility_seconds": 12,
                    "vitals_is_simulated": True,
                    "gps_lat": 16.3067,
                    "gps_lng": 80.4365,
                },
                headers={"X-Device-Key": DEV_SIM_DEVICE_KEY},
            )
            assert r.status_code == 201
            case_id = uuid.UUID(r.json()["case_id"])

            async with AsyncSessionLocal() as db:
                case = (await db.execute(select(Case).where(Case.id == case_id))).scalar_one()
                staff = (
                    await db.execute(select(User).where(User.hospital_id == case.hospital_id))
                ).scalar_one()
                patient_u = (
                    await db.execute(select(User).where(User.email == "patient.demo@sim.csp.local"))
                ).scalar_one()
                hosp_tok = create_access_token(
                    str(staff.id),
                    staff.role.value,
                    extra_claims={"hospital_id": str(staff.hospital_id)},
                )
                pat_tok = create_access_token(str(patient_u.id), UserRole.PATIENT.value)

            r_acc, r_can = await asyncio.gather(
                client.post(
                    f"/api/v1/hospitals/cases/{case_id}/accept",
                    headers={"Authorization": f"Bearer {hosp_tok}"},
                ),
                client.post(
                    f"/api/v1/cases/{case_id}/cancel",
                    headers={"Authorization": f"Bearer {pat_tok}"},
                ),
            )
            assert r_can.status_code == 200
            assert r_acc.status_code in (200, 409)

            async with AsyncSessionLocal() as db:
                final_case = (await db.execute(select(Case).where(Case.id == case_id))).scalar_one()
                assert final_case.status.value == "FALSE_ALARM"
                if final_case.ambulance_id is not None:
                    amb = (
                        await db.execute(
                            select(Ambulance).where(Ambulance.id == final_case.ambulance_id)
                        )
                    ).scalar_one()
                    assert amb.status == AmbulanceStatus.AVAILABLE
    finally:
        await _safe_cleanup([eid], original_statuses)


@pytest.mark.asyncio
async def test_concurrent_hospital_accept_vs_decline():
    """Simultaneous accept and decline on the same case serialize cleanly (1 succeeds, 1 conflicts)."""
    eid = f"p1_1_acc_dec_{uuid.uuid4().hex}"
    original_statuses = await _snapshot_ambulance_statuses()
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.post(
                "/api/v1/alerts/device",
                json={
                    "event_id": eid,
                    "device_uid": DEV_SIM_DEVICE_UID,
                    "triggered_at": datetime.now(UTC).isoformat(),
                    "impact_g": 4.8,
                    "immobility_seconds": 14,
                    "vitals_is_simulated": True,
                    "gps_lat": 16.3067,
                    "gps_lng": 80.4365,
                },
                headers={"X-Device-Key": DEV_SIM_DEVICE_KEY},
            )
            assert r.status_code == 201
            case_id = uuid.UUID(r.json()["case_id"])

            async with AsyncSessionLocal() as db:
                case = (await db.execute(select(Case).where(Case.id == case_id))).scalar_one()
                staff = (
                    await db.execute(select(User).where(User.hospital_id == case.hospital_id))
                ).scalar_one()
                tok = create_access_token(
                    str(staff.id),
                    staff.role.value,
                    extra_claims={"hospital_id": str(staff.hospital_id)},
                )

            r_acc, r_dec = await asyncio.gather(
                client.post(
                    f"/api/v1/hospitals/cases/{case_id}/accept",
                    headers={"Authorization": f"Bearer {tok}"},
                ),
                client.post(
                    f"/api/v1/hospitals/cases/{case_id}/decline",
                    json={"reason": "Concurrent decline test"},
                    headers={"Authorization": f"Bearer {tok}"},
                ),
            )
            statuses = sorted([r_acc.status_code, r_dec.status_code])
            assert statuses[0] == 200
            assert statuses[1] in (403, 409)
    finally:
        await _safe_cleanup([eid], original_statuses)


@pytest.mark.asyncio
async def test_concurrent_driver_availability_vs_ambulance_assignment():
    """Driver going OFFLINE racing with hospital accept yields consistent unit & case state."""
    eid = f"p1_1_drv_avail_{uuid.uuid4().hex}"
    original_statuses = await _snapshot_ambulance_statuses()
    transport = httpx.ASGITransport(app=app)
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(Ambulance)
                .where(Ambulance.vehicle_number != "AP07-SIM-101")
                .values(status=AmbulanceStatus.OFFLINE)
            )
            await db.execute(
                update(Ambulance)
                .where(Ambulance.vehicle_number == "AP07-SIM-101")
                .values(status=AmbulanceStatus.AVAILABLE)
            )
            driver_u = (
                await db.execute(select(User).where(User.email == "driver.101@sim.csp.local"))
            ).scalar_one()
            drv_tok = create_access_token(str(driver_u.id), UserRole.DRIVER.value)
            await db.commit()

        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.post(
                "/api/v1/alerts/device",
                json={
                    "event_id": eid,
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
            assert r.status_code == 201
            case_id = uuid.UUID(r.json()["case_id"])

            async with AsyncSessionLocal() as db:
                case = (await db.execute(select(Case).where(Case.id == case_id))).scalar_one()
                staff = (
                    await db.execute(select(User).where(User.hospital_id == case.hospital_id))
                ).scalar_one()
                hosp_tok = create_access_token(
                    str(staff.id),
                    staff.role.value,
                    extra_claims={"hospital_id": str(staff.hospital_id)},
                )

            r_acc, r_off = await asyncio.gather(
                client.post(
                    f"/api/v1/hospitals/cases/{case_id}/accept",
                    headers={"Authorization": f"Bearer {hosp_tok}"},
                ),
                client.patch(
                    "/api/v1/drivers/me/status",
                    json={"status": "OFFLINE"},
                    headers={"Authorization": f"Bearer {drv_tok}"},
                ),
            )
            assert r_acc.status_code == 200
            acc_body = r_acc.json()
            if acc_body["ambulance"] is not None:
                assert r_off.status_code == 409
                assert acc_body["status"] == "AMBULANCE_ASSIGNED"
            else:
                assert r_off.status_code == 200
                assert acc_body["status"] == "HOSPITAL_ACCEPTED"
                assert acc_body["dispatch_warning"] is not None
    finally:
        await _safe_cleanup([eid], original_statuses)


@pytest.mark.asyncio
async def test_concurrent_driver_status_vs_patient_cancel():
    """Driver EN_ROUTE update racing with patient FALSE_ALARM cancel preserves consistent state."""
    eid = f"p1_1_drv_cancel_{uuid.uuid4().hex}"
    original_statuses = await _snapshot_ambulance_statuses()
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.post(
                "/api/v1/alerts/device",
                json={
                    "event_id": eid,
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
            assert r.status_code == 201
            case_id = uuid.UUID(r.json()["case_id"])

            async with AsyncSessionLocal() as db:
                case = (await db.execute(select(Case).where(Case.id == case_id))).scalar_one()
                staff = (
                    await db.execute(select(User).where(User.hospital_id == case.hospital_id))
                ).scalar_one()
                patient_u = (
                    await db.execute(select(User).where(User.email == "patient.demo@sim.csp.local"))
                ).scalar_one()
                hosp_tok = create_access_token(
                    str(staff.id),
                    staff.role.value,
                    extra_claims={"hospital_id": str(staff.hospital_id)},
                )
                pat_tok = create_access_token(str(patient_u.id), UserRole.PATIENT.value)

            r_acc = await client.post(
                f"/api/v1/hospitals/cases/{case_id}/accept",
                headers={"Authorization": f"Bearer {hosp_tok}"},
            )
            assert r_acc.status_code == 200
            amb_id = uuid.UUID(r_acc.json()["ambulance"]["id"])

            async with AsyncSessionLocal() as db:
                amb = (await db.execute(select(Ambulance).where(Ambulance.id == amb_id))).scalar_one()
                drv_tok = create_access_token(str(amb.driver_user_id), UserRole.DRIVER.value)

            r_drv, r_can = await asyncio.gather(
                client.patch(
                    f"/api/v1/drivers/me/cases/{case_id}/status",
                    json={"status": "EN_ROUTE"},
                    headers={"Authorization": f"Bearer {drv_tok}"},
                ),
                client.post(
                    f"/api/v1/cases/{case_id}/cancel",
                    headers={"Authorization": f"Bearer {pat_tok}"},
                ),
            )
            assert r_can.status_code == 200
            assert r_drv.status_code in (200, 409)

            async with AsyncSessionLocal() as db:
                final_case = (await db.execute(select(Case).where(Case.id == case_id))).scalar_one()
                final_amb = (await db.execute(select(Ambulance).where(Ambulance.id == amb_id))).scalar_one()
                assert final_case.status.value == "FALSE_ALARM"
                assert final_amb.status == AmbulanceStatus.AVAILABLE
    finally:
        await _safe_cleanup([eid], original_statuses)
