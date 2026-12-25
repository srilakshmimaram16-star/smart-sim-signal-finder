"""Coverage search, CSV validation/import, ranking, and survey moderation."""

from __future__ import annotations

import csv
import hashlib
import io
import math
from datetime import datetime, timedelta, timezone
from typing import Any

from models import db
from models.entities import format_coverage_row, format_measurement_row, utc_now, utc_now_iso
from providers.coverage_provider import build_coverage_provider
from services.geolocation import bearing_degrees, cardinal_direction, normalize_operator, validate_coordinates

ALLOWED_COVERAGE_TYPES = {"measured", "predicted", "tower_reference"}
ALLOWED_SERVICE_STATUSES = {"IN_SERVICE", "OUT_OF_SERVICE", "EMERGENCY_ONLY", "UNKNOWN"}
REQUIRED_CSV_COLUMNS = ("operator", "latitude", "longitude", "coverage_type", "source", "recorded_at")


def parse_iso_timestamp(raw: str | None) -> datetime:
    if not raw or not str(raw).strip():
        raise ValueError("recorded_at timestamp is required (ISO-8601 format, e.g. 2026-12-01T10:00:00Z).")
    text = str(raw).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_coverage_hash(
    operator: str,
    lat: float,
    lon: float,
    coverage_type: str,
    source: str,
    recorded_at: datetime,
    is_demo: bool,
) -> str:
    payload = (
        f"{operator}|{lat:.5f}|{lon:.5f}|{coverage_type}|"
        f"{source.strip().lower()}|{recorded_at.strftime('%Y-%m-%dT%H:%M')}|{int(is_demo)}"
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compute_measurement_hash(
    anonymous_session_id: str,
    operator: str,
    lat: float,
    lon: float,
    recorded_at: datetime,
    service_state: str,
) -> str:
    payload = (
        f"{anonymous_session_id}|{operator}|{lat:.5f}|{lon:.5f}|"
        f"{recorded_at.strftime('%Y-%m-%dT%H:%M:%S')}|{service_state}"
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _confidence_and_limitations(candidate: dict[str, Any], stale_days: int) -> tuple[str, str, bool, float]:
    """Return (confidence_label, limitation_text, is_stale, rank_penalty_score)."""
    c_type = candidate.get("coverage_type", "predicted")
    is_demo = bool(candidate.get("is_demo", False))
    service_status = candidate.get("service_status")
    rec_raw = candidate.get("recorded_at")
    age_days: float | None = None
    is_stale = False

    if rec_raw:
        try:
            rec_dt = parse_iso_timestamp(rec_raw)
            age_days = max(0.0, (utc_now() - rec_dt).total_seconds() / 86400.0)
            is_stale = age_days > stale_days
        except ValueError:
            is_stale = True
    else:
        is_stale = True

    if is_demo:
        return (
            "DEMO only (not real)",
            "Synthetic demonstration point for testing UI/navigation only. Do not walk here expecting signal.",
            False,
            0.0,
        )

    base_score = 0.0
    if c_type == "measured":
        if service_status == "IN_SERVICE":
            confidence = "Previously measured (historical)"
            base_score = 0.0
        elif service_status == "OUT_OF_SERVICE":
            confidence = "Measured OUT OF SERVICE"
            base_score = 5000.0
        elif service_status == "EMERGENCY_ONLY":
            confidence = "Measured emergency-only"
            base_score = 2000.0
        else:
            confidence = "Previously measured (status unknown)"
            base_score = 350.0
        limitation = (
            "Historical measurement from an earlier date/device; does not guarantee current voice or data service."
        )
    elif c_type == "predicted":
        confidence = "Predicted coverage"
        base_score = 250.0
        limitation = (
            "Predicted from coverage data or model; terrain, weather, and buildings affect live signal."
        )
    else:
        confidence = "Tower reference only"
        base_score = 900.0
        limitation = (
            "Cell tower location reference only. A nearby tower does NOT prove active or usable service for your SIM."
        )

    if is_stale:
        base_score += 450.0
        limitation += f" Data is older than {stale_days} days (or undated)."
    elif age_days is not None:
        base_score += min(age_days * 2.0, 200.0)

    acc = candidate.get("accuracy_m")
    if isinstance(acc, (int, float)) and acc > 50:
        base_score += min(acc, 300.0)

    return confidence, limitation, is_stale, base_score


def search_nearby_coverage(
    app_config,
    operator: str,
    lat: float,
    lon: float,
    radius_m: int,
    include_demo: bool = False,
) -> dict[str, Any]:
    """Search real coverage candidates (or explicitly isolated demo data)."""
    allow_demo_globally = bool(app_config.get("ENABLE_DEMO_DATA", False))
    effective_demo = bool(include_demo and allow_demo_globally)
    warnings: list[str] = []

    if include_demo and not allow_demo_globally:
        warnings.append(
            "Demo mode is disabled on this server (ENABLE_DEMO_DATA=false). Returning real data only."
        )

    provider = build_coverage_provider(app_config)
    raw_candidates, provider_warnings = provider.search(
        operator=operator,
        lat=lat,
        lon=lon,
        radius_m=radius_m,
        include_demo=effective_demo,
    )
    warnings.extend(provider_warnings)

    stale_days = int(app_config.get("COVERAGE_STALE_DAYS", 90))
    enriched: list[dict[str, Any]] = []
    for item in raw_candidates:
        # Exclude confirmed OUT_OF_SERVICE points from top recommendations (keep visible with clear label)
        confidence, limitation, is_stale, penalty = _confidence_and_limitations(item, stale_days)
        dist = float(item.get("straight_line_distance_m", 0.0))
        brng = bearing_degrees(lat, lon, float(item["latitude"]), float(item["longitude"]))
        item.update(
            {
                "confidence_label": confidence,
                "limitations": limitation,
                "is_stale": is_stale,
                "bearing_deg": round(brng, 1),
                "direction": cardinal_direction(brng),
                "walking_route_distance_m": None,
                "landmark_note": (
                    "Landmark is only a walking reference, not proof of cellular coverage."
                    if item.get("landmark")
                    else None
                ),
                "_rank_score": dist + penalty,
            }
        )
        enriched.append(item)

    enriched.sort(key=lambda c: c["_rank_score"])
    for item in enriched:
        item.pop("_rank_score", None)

    # Recommend nearest suitable candidate (never recommend OUT_OF_SERVICE)
    recommended = next(
        (c for c in enriched if c.get("service_status") != "OUT_OF_SERVICE"),
        None,
    )

    if not enriched:
        status = "no_data"
        message = (
            f"No verified coverage data available for {operator} within {radius_m} m. "
            "Import verified CSV records, enable a coverage API provider, or try a larger radius."
        )
    else:
        status = "demo_data" if effective_demo else "ok"
        message = (
            f"Found {len(enriched)} {'DEMO ' if effective_demo else ''}candidate(s) for {operator} "
            f"within {radius_m} m. Select one to request a real walking route."
        )

    return {
        "status": status,
        "message": message,
        "operator": operator,
        "origin": {"latitude": lat, "longitude": lon},
        "radius_m": radius_m,
        "provider": provider.name,
        "is_demo_mode": effective_demo,
        "recommended_id": recommended["id"] if recommended else None,
        "candidates": enriched[:25],
        "warnings": warnings,
        "note": (
            "Browser cannot verify live cellular service. Coverage candidates are predictions, "
            "historical measurements, or tower references — never a guarantee of live signal."
        ),
    }


def _parse_optional_float(raw: str | None, field_name: str, min_v: float, max_v: float) -> float | None:
    if raw is None or str(raw).strip() == "":
        return None
    try:
        val = float(str(raw).strip())
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid number.") from exc
    if math.isnan(val) or math.isinf(val) or not (min_v <= val <= max_v):
        raise ValueError(f"{field_name} must be between {min_v} and {max_v}.")
    return val


def import_coverage_csv_text(csv_text: str, is_demo: bool = False) -> dict[str, Any]:
    """Validate and import coverage CSV rows strictly."""
    if not csv_text or not csv_text.strip():
        raise ValueError("CSV file is empty.")

    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise ValueError("CSV header row is missing.")

    headers = {h.strip().lower() for h in reader.fieldnames if h}
    missing = [col for col in REQUIRED_CSV_COLUMNS if col not in headers]
    if missing:
        raise ValueError(f"CSV is missing required column(s): {', '.join(missing)}.")

    imported = 0
    skipped_duplicates = 0
    errors: list[dict[str, Any]] = []

    for row_num, raw_row in enumerate(reader, start=2):
        row = {(k.strip().lower() if k else ""): (v.strip() if isinstance(v, str) else v) for k, v in raw_row.items()}
        if not any(row.values()):
            continue
        try:
            operator = normalize_operator(row.get("operator"))
            if not operator:
                raise ValueError("operator must be one of: Jio, Airtel, Vi, BSNL.")
            lat, lon = validate_coordinates(row.get("latitude"), row.get("longitude"))

            c_type = (row.get("coverage_type") or "").lower()
            if c_type not in ALLOWED_COVERAGE_TYPES:
                raise ValueError("coverage_type must be one of: measured, predicted, tower_reference.")

            signal_dbm = _parse_optional_float(row.get("signal_dbm"), "signal_dbm", -160.0, -20.0)
            accuracy_m = _parse_optional_float(row.get("accuracy_m"), "accuracy_m", 0.0, 50000.0)

            raw_status = (row.get("service_status") or "").upper()
            service_status = raw_status if raw_status else None
            if service_status and service_status not in ALLOWED_SERVICE_STATUSES:
                raise ValueError(
                    "service_status must be one of: IN_SERVICE, OUT_OF_SERVICE, EMERGENCY_ONLY, UNKNOWN."
                )

            source = (row.get("source") or "").strip()[:120]
            if not source:
                raise ValueError("source is required.")

            row_is_demo = bool(is_demo or source.upper().startswith("DEMO"))
            recorded_at = parse_iso_timestamp(row.get("recorded_at"))
            landmark = (row.get("landmark") or "").strip()[:160] or None

            dedup_hash = compute_coverage_hash(
                operator, lat, lon, c_type, source, recorded_at, row_is_demo
            )
            if db.fetchone("SELECT id FROM coverage_records WHERE dedup_hash = ?", (dedup_hash,)):
                skipped_duplicates += 1
                continue

            db.execute(
                """
                INSERT INTO coverage_records (
                    operator, latitude, longitude, coverage_type, signal_dbm,
                    service_status, source, recorded_at, accuracy_m, landmark,
                    verified_status, is_demo, dedup_hash, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    operator,
                    lat,
                    lon,
                    c_type,
                    signal_dbm,
                    service_status,
                    source,
                    recorded_at.isoformat(),
                    accuracy_m,
                    landmark,
                    "demo" if row_is_demo else "imported_admin",
                    1 if row_is_demo else 0,
                    dedup_hash,
                    utc_now_iso(),
                ),
            )
            imported += 1
        except Exception as exc:
            errors.append({"row": row_num, "error": str(exc)})

    db.commit()
    return {
        "imported": imported,
        "skipped_duplicates": skipped_duplicates,
        "errors": errors,
        "is_demo_flagged": is_demo,
    }


def save_consented_measurements(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Validate and store anonymized consented measurements for moderation."""
    if not isinstance(records, list) or not records:
        raise ValueError("Provide a non-empty 'measurements' list.")
    if len(records) > 200:
        raise ValueError("Maximum 200 measurements per upload batch.")

    accepted = 0
    skipped_duplicates = 0
    errors: list[dict[str, Any]] = []

    for idx, item in enumerate(records, start=1):
        try:
            if not isinstance(item, dict):
                raise ValueError("Each measurement must be a JSON object.")
            if item.get("consent_confirmed") is not True:
                raise ValueError("Explicit user consent_confirmed=true is required.")

            # Reject accidental personal/subscriber identifiers
            forbidden = {"phone_number", "msisdn", "imsi", "imei", "contacts", "iccid"}
            found_forbidden = forbidden.intersection({k.lower() for k in item.keys()})
            if found_forbidden:
                raise ValueError(f"Personal/subscriber fields are not accepted: {', '.join(sorted(found_forbidden))}.")

            session_id = str(item.get("anonymous_session_id", "")).strip()[:64]
            if not session_id or len(session_id) < 8:
                raise ValueError("anonymous_session_id (random UUID) is required.")

            operator = normalize_operator(item.get("operator"))
            if not operator:
                raise ValueError("operator must be Jio, Airtel, Vi, or BSNL.")

            lat, lon = validate_coordinates(item.get("latitude"), item.get("longitude"))
            gps_acc = _parse_optional_float(item.get("gps_accuracy_m"), "gps_accuracy_m", 0.0, 5000.0)
            if gps_acc is None:
                raise ValueError("gps_accuracy_m is required.")

            service_state = str(item.get("service_state", "")).upper().strip()
            if service_state not in ALLOWED_SERVICE_STATUSES:
                raise ValueError("service_state must be IN_SERVICE, OUT_OF_SERVICE, EMERGENCY_ONLY, or UNKNOWN.")

            signal_dbm = _parse_optional_float(item.get("signal_dbm"), "signal_dbm", -160.0, -20.0)
            rsrp_dbm = _parse_optional_float(item.get("rsrp_dbm"), "rsrp_dbm", -160.0, -20.0)
            rsrq_db = _parse_optional_float(item.get("rsrq_db"), "rsrq_db", -40.0, 10.0)
            network_type = (str(item.get("network_type") or "").strip()[:32]) or None
            is_roaming = item.get("is_roaming") if isinstance(item.get("is_roaming"), bool) else None
            recorded_at = parse_iso_timestamp(item.get("recorded_at"))

            dedup_hash = compute_measurement_hash(session_id, operator, lat, lon, recorded_at, service_state)
            if db.fetchone("SELECT id FROM consented_measurements WHERE dedup_hash = ?", (dedup_hash,)):
                skipped_duplicates += 1
                continue

            db.execute(
                """
                INSERT INTO consented_measurements (
                    anonymous_session_id, operator, latitude, longitude, gps_accuracy_m,
                    signal_dbm, rsrp_dbm, rsrq_db, network_type, service_state,
                    is_roaming, recorded_at, consent_confirmed, moderation_status,
                    dedup_hash, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'pending', ?, ?)
                """,
                (
                    session_id,
                    operator,
                    lat,
                    lon,
                    gps_acc,
                    signal_dbm,
                    rsrp_dbm,
                    rsrq_db,
                    network_type,
                    service_state,
                    (1 if is_roaming else 0) if is_roaming is not None else None,
                    recorded_at.isoformat(),
                    dedup_hash,
                    utc_now_iso(),
                ),
            )
            accepted += 1
        except Exception as exc:
            errors.append({"index": idx, "error": str(exc)})

    db.commit()
    return {
        "accepted_pending_moderation": accepted,
        "skipped_duplicates": skipped_duplicates,
        "errors": errors,
    }


def moderate_measurement(measurement_id: int, decision: str) -> dict[str, Any]:
    """Approve or reject a pending measurement; approved items become CoverageRecord."""
    if decision not in {"approved", "rejected"}:
        raise ValueError("decision must be 'approved' or 'rejected'.")

    m = db.fetchone("SELECT * FROM consented_measurements WHERE id = ?", (measurement_id,))
    if not m:
        raise LookupError("Measurement not found.")

    db.execute(
        "UPDATE consented_measurements SET moderation_status = ? WHERE id = ?",
        (decision, measurement_id),
    )
    m["moderation_status"] = decision
    promoted_record = None

    if decision == "approved":
        rec_dt = parse_iso_timestamp(str(m["recorded_at"]))
        source = f"Consented Field Survey ({m.get('network_type') or 'Cellular'})"
        dedup = compute_coverage_hash(
            m["operator"], float(m["latitude"]), float(m["longitude"]), "measured", source, rec_dt, False
        )
        existing = db.fetchone("SELECT * FROM coverage_records WHERE dedup_hash = ?", (dedup,))
        if not existing:
            sig = m["rsrp_dbm"] if m.get("rsrp_dbm") is not None else m.get("signal_dbm")
            db.execute(
                """
                INSERT INTO coverage_records (
                    operator, latitude, longitude, coverage_type, signal_dbm,
                    service_status, source, recorded_at, accuracy_m, landmark,
                    verified_status, is_demo, dedup_hash, created_at
                ) VALUES (?, ?, ?, 'measured', ?, ?, ?, ?, ?, NULL, 'community_approved', 0, ?, ?)
                """,
                (
                    m["operator"],
                    float(m["latitude"]),
                    float(m["longitude"]),
                    sig,
                    m["service_state"],
                    source,
                    rec_dt.isoformat(),
                    float(m["gps_accuracy_m"]),
                    dedup,
                    utc_now_iso(),
                ),
            )
            existing = db.fetchone("SELECT * FROM coverage_records WHERE dedup_hash = ?", (dedup,))
        promoted_record = format_coverage_row(existing) if existing else None

    db.commit()
    return {"measurement": format_measurement_row(m), "promoted_coverage_record": promoted_record}


def purge_old_measurements(retention_days: int) -> int:
    cutoff = (utc_now() - timedelta(days=retention_days)).isoformat()
    cur = db.execute("DELETE FROM consented_measurements WHERE created_at < ?", (cutoff,))
    deleted = cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else 0
    cur.close()
    db.commit()
    return deleted
