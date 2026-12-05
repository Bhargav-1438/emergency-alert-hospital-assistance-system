"""Hardware-independent Smart Wristband & Patient Location Simulator.

Simulates:
- MPU6050 impact + immobility trigger
- MAX30102 vitals explicitly labelled with vitals_is_simulated=True (or null)
- Local alert queue with retry-until-acknowledgement (ack_status == "ACKNOWLEDGED")
- Device active-case status synchronization
- Optional Patient PWA location update
"""

import argparse
import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx


class NonRetryableAlertError(Exception):
    """Raised when the backend rejects a queued alert with a 4xx client/auth error."""

    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"Non-retryable HTTP {status_code}: {detail}")


@dataclass
class WristbandSimulator:
    """In-memory / HTTP client simulating ESP32 wristband behavior."""

    base_url: str
    device_uid: str
    device_api_key: str
    client: httpx.AsyncClient | None = None
    pending_queue: list[dict[str, Any]] = field(default_factory=list)

    def _headers(self) -> dict[str, str]:
        return {"X-Device-Key": self.device_api_key}

    async def send_telemetry(
        self,
        *,
        lat: float | None = 16.3067,
        lng: float | None = 80.4365,
        accel_magnitude_g: float = 1.02,
        is_immobile: bool = False,
        heart_rate_bpm: int | None = None,
        spo2_pct: float | None = None,
        battery_pct: int = 88,
    ) -> dict[str, Any]:
        payload = {
            "recorded_at": datetime.now(UTC).isoformat(),
            "accel_magnitude_g": accel_magnitude_g,
            "is_immobile": is_immobile,
            "heart_rate_bpm": heart_rate_bpm,
            "spo2_pct": spo2_pct,
            "vitals_is_simulated": True,
            "gps_lat": lat,
            "gps_lng": lng,
            "battery_pct": battery_pct,
        }
        url = f"{self.base_url.rstrip('/')}/api/v1/devices/{self.device_uid}/telemetry"
        if self.client is not None:
            resp = await self.client.post(url, json=payload, headers=self._headers())
            resp.raise_for_status()
            return resp.json()
        async with httpx.AsyncClient(timeout=10.0) as c:
            resp = await c.post(url, json=payload, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    def queue_emergency_alert(
        self,
        *,
        event_id: str | None = None,
        impact_g: float = 4.9,
        immobility_seconds: int = 15,
        heart_rate_bpm: int | None = 116,
        spo2_pct: float | None = 94.0,
        gps_lat: float | None = 16.3067,
        gps_lng: float | None = 80.4365,
    ) -> dict[str, Any]:
        """Enqueue an emergency alert locally (works offline until flushed)."""
        evt = {
            "event_id": event_id or f"sim_{self.device_uid}_{uuid.uuid4().hex[:10]}",
            "device_uid": self.device_uid,
            "triggered_at": datetime.now(UTC).isoformat(),
            "impact_g": impact_g,
            "immobility_seconds": immobility_seconds,
            "heart_rate_bpm": heart_rate_bpm,
            "spo2_pct": spo2_pct,
            "vitals_is_simulated": True,
            "gps_lat": gps_lat,
            "gps_lng": gps_lng,
        }
        self.pending_queue.append(evt)
        return evt

    async def flush_alert_queue(self, max_retries: int = 3, retry_delay: float = 1.0) -> list[dict[str, Any]]:
        """Retry queued emergency alerts until backend returns ack_status == 'ACKNOWLEDGED'."""
        acks: list[dict[str, Any]] = []
        url = f"{self.base_url.rstrip('/')}/api/v1/alerts/device"

        while self.pending_queue:
            evt = self.pending_queue[0]
            acknowledged = False
            for attempt in range(max_retries):
                try:
                    if self.client is not None:
                        resp = await self.client.post(url, json=evt, headers=self._headers())
                    else:
                        async with httpx.AsyncClient(timeout=10.0) as c:
                            resp = await c.post(url, json=evt, headers=self._headers())
                    if resp.status_code in (200, 201):
                        body = resp.json()
                        if body.get("ack_status") == "ACKNOWLEDGED":
                            acks.append(body)
                            self.pending_queue.pop(0)
                            acknowledged = True
                            break
                    elif 400 <= resp.status_code < 500:
                        raise NonRetryableAlertError(resp.status_code, resp.text)
                except httpx.HTTPError:
                    pass
                if attempt < max_retries - 1:
                    await asyncio.sleep(retry_delay)
            if not acknowledged:
                break
        return acks

    async def sync_active_case(self) -> dict[str, Any]:
        """Poll GET /api/v1/devices/{device_uid}/active-case for status updates."""
        url = f"{self.base_url.rstrip('/')}/api/v1/devices/{self.device_uid}/active-case"
        if self.client is not None:
            resp = await self.client.get(url, headers=self._headers())
            resp.raise_for_status()
            return resp.json()
        async with httpx.AsyncClient(timeout=10.0) as c:
            resp = await c.get(url, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    async def update_patient_pwa_location(
        self,
        *,
        patient_jwt: str,
        lat: float,
        lng: float,
        accuracy_m: float = 15.0,
    ) -> dict[str, Any]:
        """Simulate a Patient PWA location update."""
        url = f"{self.base_url.rstrip('/')}/api/v1/patients/me/location"
        headers = {"Authorization": f"Bearer {patient_jwt}"}
        payload = {"lat": lat, "lng": lng, "accuracy_m": accuracy_m}
        if self.client is not None:
            resp = await self.client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            return resp.json()
        async with httpx.AsyncClient(timeout=10.0) as c:
            resp = await c.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            return resp.json()


async def _cli_main() -> None:
    parser = argparse.ArgumentParser(description="CSP Smart Wristband Simulator")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--device-uid", default="WB-GNT-SIM-001")
    parser.add_argument("--device-key", required=True)
    parser.add_argument("--lat", type=float, default=16.3067)
    parser.add_argument("--lng", type=float, default=80.4365)
    args = parser.parse_args()

    sim = WristbandSimulator(
        base_url=args.base_url,
        device_uid=args.device_uid,
        device_api_key=args.device_key,
    )
    telem = await sim.send_telemetry(lat=args.lat, lng=args.lng)
    print("Telemetry:", telem)
    sim.queue_emergency_alert(gps_lat=args.lat, gps_lng=args.lng)
    acks = await sim.flush_alert_queue()
    print("Alert Ack:", acks)
    active = await sim.sync_active_case()
    print("Active Case Sync:", active)


if __name__ == "__main__":
    asyncio.run(_cli_main())
