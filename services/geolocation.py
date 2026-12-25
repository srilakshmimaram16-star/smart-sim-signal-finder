"""Geolocation validation and spatial geometry utilities."""

from __future__ import annotations

import math
from typing import Iterable, Sequence

EARTH_RADIUS_M = 6_371_000.0
SUPPORTED_OPERATORS = {"jio": "Jio", "airtel": "Airtel", "vi": "Vi", "bsnl": "BSNL"}
SUPPORTED_LANGUAGES = {"te", "en", "hi"}
CARDINAL_DIRECTIONS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def normalize_operator(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip().lower()
    aliases = {
        "reliance jio": "Jio",
        "jio 4g": "Jio",
        "jio 5g": "Jio",
        "bharti airtel": "Airtel",
        "vodafone idea": "Vi",
        "vodafone": "Vi",
        "idea": "Vi",
        "vi india": "Vi",
        "bsnl mobile": "BSNL",
    }
    if cleaned in SUPPORTED_OPERATORS:
        return SUPPORTED_OPERATORS[cleaned]
    return aliases.get(cleaned)


def normalize_language(raw: str | None) -> str:
    if not raw or not isinstance(raw, str):
        return "en"
    code = raw.strip().lower().split("-")[0]
    return code if code in SUPPORTED_LANGUAGES else "en"


def validate_coordinates(lat_raw, lon_raw) -> tuple[float, float]:
    """Validate latitude/longitude numbers and reject NaN/inf/out-of-range."""
    try:
        lat = float(lat_raw)
        lon = float(lon_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("Latitude and longitude must be valid numbers.") from exc

    if math.isnan(lat) or math.isnan(lon) or math.isinf(lat) or math.isinf(lon):
        raise ValueError("Latitude and longitude must be finite numbers.")
    if not (-90.0 <= lat <= 90.0):
        raise ValueError("Latitude must be between -90 and 90.")
    if not (-180.0 <= lon <= 180.0):
        raise ValueError("Longitude must be between -180 and 180.")
    return lat, lon


def validate_radius(radius_raw, allowed: Iterable[int] = (500, 1000, 2000, 5000)) -> int:
    try:
        radius = int(radius_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("Radius must be an integer in meters.") from exc
    if radius < 100 or radius > 20000:
        raise ValueError("Radius must be between 100 and 20000 meters.")
    # Snap gently only if outside explicit options? Keep exact validated value.
    return radius


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Straight-line great-circle distance in meters."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_M * c


def bearing_degrees(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial compass bearing from point 1 to point 2 in degrees [0, 360)."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dlambda = math.radians(lon2 - lon1)
    y = math.sin(dlambda) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlambda)
    brng = math.degrees(math.atan2(y, x))
    return (brng + 360.0) % 360.0


def cardinal_direction(bearing_deg: float) -> str:
    idx = int((bearing_deg + 22.5) // 45) % 8
    return CARDINAL_DIRECTIONS[idx]


def bounding_box(lat: float, lon: float, radius_m: float) -> tuple[float, float, float, float]:
    """Return (min_lat, min_lon, max_lat, max_lon) enclosing radius_m around (lat, lon)."""
    lat_delta = math.degrees(radius_m / EARTH_RADIUS_M)
    cos_lat = max(0.01, abs(math.cos(math.radians(lat))))
    lon_delta = math.degrees(radius_m / (EARTH_RADIUS_M * cos_lat))
    return (
        max(-90.0, lat - lat_delta),
        max(-180.0, lon - lon_delta),
        min(90.0, lat + lat_delta),
        min(180.0, lon + lon_delta),
    )


def _to_local_xy(lat: float, lon: float, ref_lat: float, ref_lon: float) -> tuple[float, float]:
    """Equirectangular local projection in meters (accurate over short walking distances)."""
    x = math.radians(lon - ref_lon) * math.cos(math.radians(ref_lat)) * EARTH_RADIUS_M
    y = math.radians(lat - ref_lat) * EARTH_RADIUS_M
    return x, y


def point_to_segment_distance_m(
    lat: float, lon: float, a_lat: float, a_lon: float, b_lat: float, b_lon: float
) -> float:
    px, py = _to_local_xy(lat, lon, a_lat, a_lon)
    bx, by = _to_local_xy(b_lat, b_lon, a_lat, a_lon)
    seg_len_sq = bx * bx + by * by
    if seg_len_sq <= 1e-6:
        return math.hypot(px, py)
    t = max(0.0, min(1.0, (px * bx + py * by) / seg_len_sq))
    proj_x = t * bx
    proj_y = t * by
    return math.hypot(px - proj_x, py - proj_y)


def distance_to_route_m(lat: float, lon: float, coords_latlon: Sequence[Sequence[float]]) -> float:
    """Minimum distance in meters from (lat, lon) to a polyline of [lat, lon] pairs."""
    if not coords_latlon:
        return float("inf")
    if len(coords_latlon) == 1:
        return haversine_m(lat, lon, coords_latlon[0][0], coords_latlon[0][1])

    best = float("inf")
    for i in range(len(coords_latlon) - 1):
        a = coords_latlon[i]
        b = coords_latlon[i + 1]
        dist = point_to_segment_distance_m(lat, lon, a[0], a[1], b[0], b[1])
        if dist < best:
            best = dist
    return best
