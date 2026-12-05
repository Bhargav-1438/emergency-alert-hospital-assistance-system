"""OSRM driving route & ETA client with Haversine fallback."""

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from app.core.config import get_settings

EARTH_RADIUS_METERS = 6_371_000.0
FALLBACK_SPEED_MPS = 40_000.0 / 3600.0  # 40 km/h urban average


@dataclass(slots=True)
class RouteResult:
    distance_meters: float
    duration_seconds: float
    eta_at: datetime
    geometry_geojson: dict[str, Any]
    route_source: str  # "OSRM" | "HAVERSINE_FALLBACK"
    is_simulated_eta: bool


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance in meters between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2.0 * EARTH_RADIUS_METERS * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _haversine_fallback(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
) -> RouteResult:
    dist_m = haversine_meters(origin_lat, origin_lng, dest_lat, dest_lng)
    duration_s = max(60.0, dist_m / FALLBACK_SPEED_MPS)
    return RouteResult(
        distance_meters=round(dist_m, 1),
        duration_seconds=round(duration_s, 1),
        eta_at=datetime.now(UTC) + timedelta(seconds=duration_s),
        geometry_geojson={
            "type": "LineString",
            "coordinates": [[origin_lng, origin_lat], [dest_lng, dest_lat]],
        },
        route_source="HAVERSINE_FALLBACK",
        is_simulated_eta=True,
    )


async def calculate_route_and_eta(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    *,
    timeout_seconds: float = 5.0,
) -> RouteResult:
    """Query OSRM driving route and ETA; fall back to Haversine on any failure."""
    settings = get_settings()
    base_url = settings.OSRM_BASE_URL.rstrip("/")
    url = (
        f"{base_url}/route/v1/driving/"
        f"{origin_lng},{origin_lat};{dest_lng},{dest_lat}"
        "?overview=full&geometries=geojson"
    )
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()

        if data.get("code") != "Ok" or not data.get("routes"):
            return _haversine_fallback(origin_lat, origin_lng, dest_lat, dest_lng)

        route = data["routes"][0]
        distance_m = float(route["distance"])
        duration_s = float(route["duration"])
        geometry = route.get("geometry") or {
            "type": "LineString",
            "coordinates": [[origin_lng, origin_lat], [dest_lng, dest_lat]],
        }
        return RouteResult(
            distance_meters=round(distance_m, 1),
            duration_seconds=round(duration_s, 1),
            eta_at=datetime.now(UTC) + timedelta(seconds=duration_s),
            geometry_geojson=geometry,
            route_source="OSRM",
            is_simulated_eta=False,
        )
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        return _haversine_fallback(origin_lat, origin_lng, dest_lat, dest_lng)
