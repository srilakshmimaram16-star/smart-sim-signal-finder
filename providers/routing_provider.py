"""Pluggable pedestrian walking route providers (never fabricate routes)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import requests


class RoutingError(Exception):
    """Raised when a real pedestrian route cannot be obtained."""


class RoutingProvider(ABC):
    name: str = "base"

    @abstractmethod
    def get_walking_route(
        self, start_lat: float, start_lon: float, end_lat: float, end_lon: float
    ) -> dict[str, Any]:
        """Return real pedestrian route dict or raise RoutingError."""

    @abstractmethod
    def status(self) -> dict[str, Any]:
        pass


class DisabledRoutingProvider(RoutingProvider):
    name = "none"

    def get_walking_route(
        self, start_lat: float, start_lon: float, end_lat: float, end_lon: float
    ) -> dict[str, Any]:
        raise RoutingError(
            "No pedestrian routing provider is configured. Set ROUTING_PROVIDER=ors with ORS_API_KEY "
            "or ROUTING_PROVIDER=osrm with OSRM_BASE_URL."
        )

    def status(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "configured": False,
            "requires": "ROUTING_PROVIDER=ors + ORS_API_KEY (or ROUTING_PROVIDER=osrm + OSRM_BASE_URL)",
        }


class OpenRouteServiceProvider(RoutingProvider):
    """Pedestrian routing using OpenRouteService Directions API (foot-walking)."""

    name = "ors"
    ENDPOINT = "https://api.openrouteservice.org/v2/directions/foot-walking/geojson"

    def __init__(self, api_key: str, timeout_s: float = 12.0):
        self.api_key = api_key.strip()
        self.timeout_s = timeout_s

    def get_walking_route(
        self, start_lat: float, start_lon: float, end_lat: float, end_lon: float
    ) -> dict[str, Any]:
        if not self.api_key:
            raise RoutingError("ORS_API_KEY is missing. Configure it in environment variables.")

        headers = {
            "Authorization": self.api_key,
            "Content-Type": "application/json",
            "Accept": "application/json, application/geo+json",
        }
        body = {
            # ORS expects [lon, lat]
            "coordinates": [[start_lon, start_lat], [end_lon, end_lat]],
            "instructions": True,
            "units": "m",
        }
        try:
            resp = requests.post(self.ENDPOINT, json=body, headers=headers, timeout=self.timeout_s)
        except requests.RequestException as exc:
            raise RoutingError(f"Routing service unreachable ({exc.__class__.__name__}).") from exc

        if resp.status_code != 200:
            raise RoutingError(f"OpenRouteService returned HTTP {resp.status_code}. Unable to compute walking route.")

        data = resp.json()
        features = data.get("features") or []
        if not features:
            raise RoutingError("No pedestrian route found between these coordinates.")

        feature = features[0]
        raw_coords = (feature.get("geometry") or {}).get("coordinates") or []
        if len(raw_coords) < 2:
            raise RoutingError("Routing provider returned an incomplete geometry.")

        # Convert [lon, lat] -> [lat, lon] for Leaflet convenience
        coords_latlon = [[float(c[1]), float(c[0])] for c in raw_coords]
        props = feature.get("properties") or {}
        summary = props.get("summary") or {}
        total_distance_m = float(summary.get("distance", 0.0))
        total_duration_s = float(summary.get("duration", 0.0))

        steps: list[dict[str, Any]] = []
        for seg in props.get("segments") or []:
            for step in seg.get("steps") or []:
                way_pts = step.get("way_points") or [0, 0]
                wp_idx = min(max(0, int(way_pts[0])), len(coords_latlon) - 1)
                steps.append(
                    {
                        "instruction": step.get("instruction", "Continue"),
                        "distance_m": round(float(step.get("distance", 0.0)), 1),
                        "duration_s": round(float(step.get("duration", 0.0)), 1),
                        "type": step.get("type"),
                        "name": step.get("name") or "",
                        "location": coords_latlon[wp_idx],
                        "way_point_index": wp_idx,
                    }
                )

        return {
            "provider": self.name,
            "profile": "foot-walking",
            "distance_m": round(total_distance_m, 1),
            "duration_s": round(total_duration_s, 1),
            "geometry_latlon": coords_latlon,
            "steps": steps,
            "warning": "Walking routes depend on map data and do not guarantee safe footpaths or live mobile signal.",
        }

    def status(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "configured": bool(self.api_key),
            "requires": "ORS_API_KEY",
        }


class OSRMProvider(RoutingProvider):
    """Pedestrian routing using a configured OSRM server supporting foot profile."""

    name = "osrm"

    def __init__(self, base_url: str, timeout_s: float = 12.0):
        self.base_url = base_url.strip().rstrip("/")
        self.timeout_s = timeout_s

    def get_walking_route(
        self, start_lat: float, start_lon: float, end_lat: float, end_lon: float
    ) -> dict[str, Any]:
        if not self.base_url:
            raise RoutingError("OSRM_BASE_URL is not configured.")

        url = (
            f"{self.base_url}/route/v1/foot/"
            f"{start_lon:.6f},{start_lat:.6f};{end_lon:.6f},{end_lat:.6f}"
        )
        params = {
            "overview": "full",
            "geometries": "geojson",
            "steps": "true",
        }
        try:
            resp = requests.get(url, params=params, timeout=self.timeout_s)
        except requests.RequestException as exc:
            raise RoutingError(f"OSRM routing service unreachable ({exc.__class__.__name__}).") from exc

        if resp.status_code != 200:
            raise RoutingError(f"OSRM returned HTTP {resp.status_code}.")

        data = resp.json()
        routes = data.get("routes") or []
        if data.get("code") != "Ok" or not routes:
            raise RoutingError("No pedestrian route available from OSRM.")

        route = routes[0]
        raw_coords = (route.get("geometry") or {}).get("coordinates") or []
        if len(raw_coords) < 2:
            raise RoutingError("OSRM returned an incomplete route geometry.")

        coords_latlon = [[float(c[1]), float(c[0])] for c in raw_coords]
        steps: list[dict[str, Any]] = []
        for leg in route.get("legs") or []:
            for step in leg.get("steps") or []:
                maneuver = step.get("maneuver") or {}
                m_type = maneuver.get("type", "continue")
                modifier = maneuver.get("modifier", "")
                road = step.get("name") or ""
                loc = maneuver.get("location")
                latlon = [float(loc[1]), float(loc[0])] if isinstance(loc, list) and len(loc) == 2 else coords_latlon[0]
                text = f"{m_type} {modifier}".strip().capitalize()
                if road:
                    text = f"{text} onto {road}"
                steps.append(
                    {
                        "instruction": text,
                        "distance_m": round(float(step.get("distance", 0.0)), 1),
                        "duration_s": round(float(step.get("duration", 0.0)), 1),
                        "type": m_type,
                        "modifier": modifier,
                        "name": road,
                        "location": latlon,
                    }
                )

        return {
            "provider": self.name,
            "profile": "foot",
            "distance_m": round(float(route.get("distance", 0.0)), 1),
            "duration_s": round(float(route.get("duration", 0.0)), 1),
            "geometry_latlon": coords_latlon,
            "steps": steps,
            "warning": "Walking routes depend on OpenStreetMap data and do not guarantee safe footpaths or live signal.",
        }

    def status(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "configured": bool(self.base_url),
            "requires": "OSRM_BASE_URL",
        }


def build_routing_provider(app_config) -> RoutingProvider:
    mode = str(app_config.get("ROUTING_PROVIDER", "none")).lower()
    timeout_s = float(app_config.get("REQUEST_TIMEOUT_S", 12.0))
    if mode == "ors":
        return OpenRouteServiceProvider(api_key=app_config.get("ORS_API_KEY", ""), timeout_s=timeout_s)
    if mode == "osrm":
        return OSRMProvider(base_url=app_config.get("OSRM_BASE_URL", ""), timeout_s=timeout_s)
    return DisabledRoutingProvider()
