"""Pedestrian walking route service."""

from __future__ import annotations

from typing import Any

from providers.routing_provider import RoutingError, build_routing_provider
from services.geolocation import bearing_degrees, cardinal_direction, haversine_m


def calculate_walking_route(
    app_config, start_lat: float, start_lon: float, end_lat: float, end_lon: float
) -> dict[str, Any]:
    straight_m = round(haversine_m(start_lat, start_lon, end_lat, end_lon), 1)
    bearing = round(bearing_degrees(start_lat, start_lon, end_lat, end_lon), 1)
    direction = cardinal_direction(bearing)

    provider = build_routing_provider(app_config)
    try:
        route = provider.get_walking_route(start_lat, start_lon, end_lat, end_lon)
        route.update(
            {
                "status": "ok",
                "straight_line_distance_m": straight_m,
                "initial_bearing_deg": bearing,
                "initial_direction": direction,
                "thresholds": {
                    "off_route_m": float(app_config.get("OFF_ROUTE_THRESHOLD_M", 45.0)),
                    "recalc_cooldown_s": int(app_config.get("ROUTE_RECALC_COOLDOWN_S", 25)),
                    "arrival_m": float(app_config.get("ARRIVAL_THRESHOLD_M", 25.0)),
                    "poor_gps_accuracy_m": float(app_config.get("POOR_GPS_ACCURACY_M", 40.0)),
                },
            }
        )
        return route
    except RoutingError as exc:
        # Honest failure: NEVER return a fake straight line labeled as a walking route!
        return {
            "status": "route_unavailable",
            "provider": provider.name,
            "message": str(exc),
            "straight_line_distance_m": straight_m,
            "initial_bearing_deg": bearing,
            "initial_direction": direction,
            "geometry_latlon": None,
            "steps": [],
            "warning": (
                "No pedestrian walking route could be calculated. The straight-line distance and "
                "bearing are shown for orientation ONLY — do NOT assume a safe walkable path exists."
            ),
            "thresholds": {
                "off_route_m": float(app_config.get("OFF_ROUTE_THRESHOLD_M", 45.0)),
                "recalc_cooldown_s": int(app_config.get("ROUTE_RECALC_COOLDOWN_S", 25)),
                "arrival_m": float(app_config.get("ARRIVAL_THRESHOLD_M", 25.0)),
                "poor_gps_accuracy_m": float(app_config.get("POOR_GPS_ACCURACY_M", 40.0)),
            },
        }
