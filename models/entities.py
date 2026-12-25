"""Data formatting helpers and timestamp utilities for DB rows."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    return utc_now().isoformat()


def _to_iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    text = str(value).strip()
    return text or None


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return bool(int(value)) if isinstance(value, (int, float)) else str(value).lower() in {"1", "true", "t", "yes"}


def _parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def format_coverage_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": f"db-{row['id']}",
        "db_id": row["id"],
        "operator": row["operator"],
        "latitude": float(row["latitude"]),
        "longitude": float(row["longitude"]),
        "coverage_type": row["coverage_type"],
        "signal_dbm": float(row["signal_dbm"]) if row.get("signal_dbm") is not None else None,
        "service_status": row.get("service_status"),
        "source": row["source"],
        "recorded_at": _to_iso(row.get("recorded_at")),
        "accuracy_m": float(row["accuracy_m"]) if row.get("accuracy_m") is not None else None,
        "landmark": row.get("landmark"),
        "verified_status": row["verified_status"],
        "is_demo": _to_bool(row.get("is_demo", False)),
    }


def format_plan_row(row: dict[str, Any], stale_days: int = 14) -> dict[str, Any]:
    verified_dt = _parse_dt(row.get("last_verified_at"))
    retrieved_dt = _parse_dt(row.get("retrieved_at"))
    computed_status = row.get("verification_status") or "needs_verification"
    is_stale = False
    if verified_dt is not None:
        age_days = (utc_now() - verified_dt).total_seconds() / 86400.0
        if age_days > stale_days:
            computed_status = "stale"
            is_stale = True
    elif computed_status == "verified":
        computed_status = "needs_verification"

    return {
        "id": row["id"],
        "operator": row["operator"],
        "plan_type": row["plan_type"],
        "circle": row["circle"],
        "plan_name": row["plan_name"],
        "price_inr": int(row["price_inr"]) if row.get("price_inr") is not None else None,
        "validity_days": int(row["validity_days"]) if row.get("validity_days") is not None else None,
        "daily_data_gb": float(row["daily_data_gb"]) if row.get("daily_data_gb") is not None else None,
        "total_data_gb": float(row["total_data_gb"]) if row.get("total_data_gb") is not None else None,
        "voice_sms_notes": row.get("voice_sms_notes"),
        "tech_tags": row.get("tech_tags"),
        "source_url": row["source_url"],
        "retrieved_at": retrieved_dt.isoformat() if retrieved_dt else None,
        "last_verified_at": verified_dt.isoformat() if verified_dt else None,
        "verification_status": computed_status,
        "is_stale": is_stale,
        "notes": row.get("notes"),
    }


def format_measurement_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "operator": row["operator"],
        "latitude": float(row["latitude"]),
        "longitude": float(row["longitude"]),
        "gps_accuracy_m": float(row["gps_accuracy_m"]),
        "signal_dbm": float(row["signal_dbm"]) if row.get("signal_dbm") is not None else None,
        "rsrp_dbm": float(row["rsrp_dbm"]) if row.get("rsrp_dbm") is not None else None,
        "rsrq_db": float(row["rsrq_db"]) if row.get("rsrq_db") is not None else None,
        "network_type": row.get("network_type"),
        "service_state": row["service_state"],
        "is_roaming": _to_bool(row["is_roaming"]) if row.get("is_roaming") is not None else None,
        "recorded_at": _to_iso(row.get("recorded_at")),
        "moderation_status": row["moderation_status"],
    }
