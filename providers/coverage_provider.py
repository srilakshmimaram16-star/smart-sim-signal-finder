"""Pluggable real coverage data provider interface and implementations."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any

import requests

from models import db
from models.entities import format_coverage_row
from services.geolocation import bounding_box, haversine_m

# Indian MCC/MNC mapping used for OpenCelliD queries (subset of major assigned codes).
# NOTE: Operators hold multiple circle-specific MNC codes; this table maps common codes
# and should be kept updated against official ITU/DOT tables.
INDIA_MCCS = (404, 405)
OPERATOR_MNC_MAP: dict[str, dict[int, set[int]]] = {
    "Jio": {
        405: {840, 854, 855, 856, 857, 858, 859, 860, 861, 862, 863, 864, 865, 866, 867, 868, 869, 870, 871, 872, 873, 874},
    },
    "Airtel": {
        404: {2, 3, 10, 16, 31, 40, 45, 49, 70, 90, 92, 93, 94, 95, 96, 97, 98},
        405: {51, 52, 53, 54, 55, 56},
    },
    "Vi": {
        404: {1, 4, 5, 7, 11, 12, 13, 14, 15, 19, 20, 22, 24, 27, 30, 43, 44, 46, 56, 60, 78, 82, 84, 86, 87, 88, 89},
        405: {66, 67, 70, 750, 751, 752, 753, 754, 755, 756, 845, 846, 848, 849, 850, 851, 852, 853},
    },
    "BSNL": {
        404: {34, 38, 51, 53, 54, 55, 57, 58, 59, 62, 64, 66, 68, 69, 71, 72, 73, 74, 75, 76, 77, 80, 81},
    },
}


class CoverageProvider(ABC):
    name: str = "base"

    @abstractmethod
    def search(
        self,
        operator: str,
        lat: float,
        lon: float,
        radius_m: int,
        include_demo: bool = False,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Return (candidates, warnings). Never invent coverage records."""

    @abstractmethod
    def status(self) -> dict[str, Any]:
        """Return configuration readiness info without exposing secrets."""


class DatabaseCoverageProvider(CoverageProvider):
    """Searches imported CSV and moderated community coverage records in SQL DB."""

    name = "database"

    def search(
        self,
        operator: str,
        lat: float,
        lon: float,
        radius_m: int,
        include_demo: bool = False,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        min_lat, min_lon, max_lat, max_lon = bounding_box(lat, lon, radius_m)
        warnings: list[str] = []

        if include_demo:
            rows = db.fetchall(
                """
                SELECT * FROM coverage_records
                WHERE operator = ?
                  AND latitude >= ? AND latitude <= ?
                  AND longitude >= ? AND longitude <= ?
                  AND is_demo = 1
                """,
                (operator, min_lat, max_lat, min_lon, max_lon),
            )
            warnings.append(
                "DEMO mode is active: returning synthetic demonstration points ONLY. "
                "Do NOT use these points for real-world navigation or signal expectations."
            )
        else:
            rows = db.fetchall(
                """
                SELECT * FROM coverage_records
                WHERE operator = ?
                  AND latitude >= ? AND latitude <= ?
                  AND longitude >= ? AND longitude <= ?
                  AND is_demo = 0
                  AND verified_status IN ('imported_admin', 'community_approved', 'provider_api')
                """,
                (operator, min_lat, max_lat, min_lon, max_lon),
            )

        results: list[dict[str, Any]] = []
        for row in rows:
            dist = haversine_m(lat, lon, float(row["latitude"]), float(row["longitude"]))
            if dist <= radius_m:
                item = format_coverage_row(row)
                item["straight_line_distance_m"] = round(dist, 1)
                results.append(item)
        return results, warnings

    def status(self) -> dict[str, Any]:
        real_row = db.fetchone("SELECT COUNT(*) AS cnt FROM coverage_records WHERE is_demo = 0")
        demo_row = db.fetchone("SELECT COUNT(*) AS cnt FROM coverage_records WHERE is_demo = 1")
        return {
            "provider": self.name,
            "configured": True,
            "real_records_count": int(real_row["cnt"]) if real_row else 0,
            "demo_records_count": int(demo_row["cnt"]) if demo_row else 0,
        }


class OpenCelliDProvider(CoverageProvider):
    """Queries OpenCelliD cell-tower coordinates API (MCC 404/405 for India).

    IMPORTANT: OpenCelliD returns crowdsourced tower locations, NOT guaranteed
    live signal or voice coverage. Results are explicitly tagged `tower_reference`.
    """

    name = "opencellid"

    def __init__(self, api_key: str, base_url: str = "https://opencellid.org", timeout_s: float = 12.0):
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s

    def search(
        self,
        operator: str,
        lat: float,
        lon: float,
        radius_m: int,
        include_demo: bool = False,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        if include_demo:
            return [], []
        if not self.api_key:
            return [], [
                "OpenCelliD API key is not configured (OPENCELLID_API_KEY). Live tower lookup skipped."
            ]

        # OpenCelliD getInArea endpoint enforces a max bbox area (<4M sq m, ~2km x 2km).
        # Clamp API query box to 950m radius (~3.6 sq km) so 2km/5km searches still work cleanly.
        api_radius_m = min(radius_m, 950)
        warnings: list[str] = []
        if radius_m > 950:
            warnings.append(
                f"OpenCelliD free area lookup is limited to ~950 m around you (requested {radius_m} m). "
                "Local database/CSV records are still searched for the full radius."
            )
        min_lat, min_lon, max_lat, max_lon = bounding_box(lat, lon, api_radius_m)
        bbox_str = f"{min_lat:.6f},{min_lon:.6f},{max_lat:.6f},{max_lon:.6f}"
        url = f"{self.base_url}/cell/getInArea"
        params = {
            "key": self.api_key,
            "BBOX": bbox_str,
            "format": "json",
            "limit": 50,
        }
        try:
            resp = requests.get(url, params=params, timeout=self.timeout_s)
        except requests.RequestException as exc:
            warnings.append(f"OpenCelliD request failed: {exc.__class__.__name__}. No tower data returned.")
            return [], warnings

        if resp.status_code != 200:
            warnings.append(f"OpenCelliD returned HTTP {resp.status_code}. Check API key or search area size.")
            return [], warnings

        try:
            payload = resp.json()
        except ValueError:
            warnings.append("OpenCelliD returned non-JSON data.")
            return [], warnings

        if isinstance(payload, dict) and payload.get("error"):
            warnings.append(f"OpenCelliD API notice: {payload.get('error')}")
            return [], warnings

        cells = payload.get("cells", []) if isinstance(payload, dict) else []
        op_mncs = OPERATOR_MNC_MAP.get(operator, {})
        results: list[dict[str, Any]] = []

        for idx, cell in enumerate(cells):
            try:
                mcc = int(cell.get("mcc", -1))
                mnc = int(cell.get("mnc", -1))
                c_lat = float(cell["lat"])
                c_lon = float(cell["lon"])
            except (KeyError, TypeError, ValueError):
                continue

            if mcc not in INDIA_MCCS or mnc not in op_mncs.get(mcc, set()):
                continue

            dist = haversine_m(lat, lon, c_lat, c_lon)
            if dist > radius_m:
                continue

            updated_unix = cell.get("updated") or cell.get("created")
            recorded_at = None
            if updated_unix:
                try:
                    recorded_at = datetime.fromtimestamp(int(updated_unix), tz=timezone.utc).isoformat()
                except (TypeError, ValueError, OSError):
                    recorded_at = None

            cell_id = cell.get("cellid", idx)
            radio = cell.get("radio", "CELL")
            acc_range = cell.get("range")
            results.append(
                {
                    "id": f"ocid-{mcc}-{mnc}-{cell_id}",
                    "operator": operator,
                    "latitude": c_lat,
                    "longitude": c_lon,
                    "coverage_type": "tower_reference",
                    "signal_dbm": None,
                    "service_status": "UNKNOWN",
                    "source": f"OpenCelliD ({radio}, MCC {mcc}/MNC {mnc})",
                    "recorded_at": recorded_at,
                    "accuracy_m": float(acc_range) if isinstance(acc_range, (int, float)) else None,
                    "landmark": None,
                    "verified_status": "provider_api",
                    "is_demo": False,
                    "straight_line_distance_m": round(dist, 1),
                }
            )

        if results:
            warnings.append(
                "OpenCelliD provides crowdsourced cell tower coordinates, NOT verified live signal or voice coverage. "
                "A nearby tower does not guarantee service."
            )
        return results, warnings

    def status(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "configured": bool(self.api_key),
            "requires_key": "OPENCELLID_API_KEY",
            "note": "Returns cell tower reference locations only (not guaranteed coverage).",
        }


class CompositeCoverageProvider(CoverageProvider):
    name = "composite"

    def __init__(self, providers: list[CoverageProvider]):
        self.providers = providers

    def search(
        self,
        operator: str,
        lat: float,
        lon: float,
        radius_m: int,
        include_demo: bool = False,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        combined: list[dict[str, Any]] = []
        warnings: list[str] = []
        for provider in self.providers:
            items, w = provider.search(operator, lat, lon, radius_m, include_demo=include_demo)
            combined.extend(items)
            warnings.extend(w)
        return combined, warnings

    def status(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "configured": True,
            "providers": [p.status() for p in self.providers],
        }


def build_coverage_provider(app_config) -> CoverageProvider:
    mode = str(app_config.get("COVERAGE_PROVIDER", "database")).lower()
    db_provider = DatabaseCoverageProvider()
    ocid_key = app_config.get("OPENCELLID_API_KEY", "")
    ocid_url = app_config.get("OPENCELLID_BASE_URL", "https://opencellid.org")
    timeout_s = float(app_config.get("REQUEST_TIMEOUT_S", 12.0))

    if mode == "opencellid":
        return OpenCelliDProvider(api_key=ocid_key, base_url=ocid_url, timeout_s=timeout_s)
    if mode == "composite":
        return CompositeCoverageProvider(
            [db_provider, OpenCelliDProvider(api_key=ocid_key, base_url=ocid_url, timeout_s=timeout_s)]
        )
    return db_provider
