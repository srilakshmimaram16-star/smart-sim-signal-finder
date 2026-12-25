"""Official operator plans retrieval & RAG knowledge store."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from models import db
from models.entities import format_plan_row, utc_now_iso

OFFICIAL_SOURCES_PATH = Path(__file__).resolve().parent.parent / "data" / "official_sources.json"


def load_official_sources() -> dict[str, Any]:
    if not OFFICIAL_SOURCES_PATH.exists():
        return {"operators": {}, "regulatory_and_open_sources": []}
    return json.loads(OFFICIAL_SOURCES_PATH.read_text(encoding="utf-8"))


def get_operator_plans(
    operator: str | None = None,
    plan_type: str | None = None,
    circle: str | None = None,
    stale_days: int = 14,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if operator:
        clauses.append("operator = ?")
        params.append(operator)
    if plan_type in {"prepaid", "postpaid"}:
        clauses.append("plan_type = ?")
        params.append(plan_type)
    if circle and circle.strip():
        like = f"%{circle.strip()}%"
        clauses.append("(LOWER(circle) LIKE LOWER(?) OR LOWER(circle) LIKE LOWER(?))")
        params.extend([like, "%All India%"])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = db.fetchall(
        f"SELECT * FROM operator_plans {where_sql} ORDER BY operator ASC, plan_type ASC, id ASC",
        params,
    )
    plans = [format_plan_row(r, stale_days=stale_days) for r in rows]
    sources = load_official_sources()

    any_verified = any(p["verification_status"] == "verified" and p["price_inr"] is not None for p in plans)
    any_stale = any(p["is_stale"] for p in plans)

    return {
        "plans": plans,
        "official_sources": sources.get("operators", {}),
        "regulatory_sources": sources.get("regulatory_and_open_sources", []),
        "has_verified_prices": any_verified,
        "has_stale_plans": any_stale,
        "stale_threshold_days": stale_days,
        "disclaimer": (
            "Recharge prices, validity, and benefits vary by telecom circle (LSA) and change frequently. "
            "Always confirm on the official operator website or app before recharging."
        ),
    }


def upsert_verified_plan(payload: dict[str, Any]) -> dict[str, Any]:
    """Allow an authorized admin to insert/update verified plan details with source URL."""
    from services.geolocation import normalize_operator

    operator = normalize_operator(payload.get("operator"))
    if not operator:
        raise ValueError("operator must be Jio, Airtel, Vi, or BSNL.")

    plan_type = str(payload.get("plan_type", "prepaid")).lower().strip()
    if plan_type not in {"prepaid", "postpaid"}:
        raise ValueError("plan_type must be prepaid or postpaid.")

    plan_name = str(payload.get("plan_name", "")).strip()[:160]
    source_url = str(payload.get("source_url", "")).strip()[:500]
    if not plan_name or not source_url.startswith("https://"):
        raise ValueError("plan_name and an official https:// source_url are required.")

    circle = str(payload.get("circle", "All India (verify circle)")).strip()[:64]
    now = utc_now_iso()
    mark_verified = bool(payload.get("mark_verified", True))
    price_inr = int(payload["price_inr"]) if payload.get("price_inr") is not None else None
    validity_days = int(payload["validity_days"]) if payload.get("validity_days") is not None else None
    daily_data_gb = float(payload["daily_data_gb"]) if payload.get("daily_data_gb") is not None else None
    total_data_gb = float(payload["total_data_gb"]) if payload.get("total_data_gb") is not None else None
    voice_sms_notes = str(payload.get("voice_sms_notes", "")).strip() or None
    tech_tags = str(payload.get("tech_tags", "")).strip()[:64] or None
    last_verified_at = now if mark_verified else None
    verification_status = "verified" if mark_verified else "needs_verification"
    notes = str(payload.get("notes", "")).strip() or None

    existing = db.fetchone(
        "SELECT id FROM operator_plans WHERE operator = ? AND plan_type = ? AND circle = ? AND plan_name = ?",
        (operator, plan_type, circle, plan_name),
    )
    if existing:
        db.execute(
            """
            UPDATE operator_plans SET
                price_inr = ?, validity_days = ?, daily_data_gb = ?, total_data_gb = ?,
                voice_sms_notes = ?, tech_tags = ?, source_url = ?, retrieved_at = ?,
                last_verified_at = ?, verification_status = ?, notes = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                price_inr,
                validity_days,
                daily_data_gb,
                total_data_gb,
                voice_sms_notes,
                tech_tags,
                source_url,
                now,
                last_verified_at,
                verification_status,
                notes,
                now,
                existing["id"],
            ),
        )
    else:
        db.execute(
            """
            INSERT INTO operator_plans (
                operator, plan_type, circle, plan_name, price_inr, validity_days,
                daily_data_gb, total_data_gb, voice_sms_notes, tech_tags, source_url,
                retrieved_at, last_verified_at, verification_status, notes, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                operator,
                plan_type,
                circle,
                plan_name,
                price_inr,
                validity_days,
                daily_data_gb,
                total_data_gb,
                voice_sms_notes,
                tech_tags,
                source_url,
                now,
                last_verified_at,
                verification_status,
                notes,
                now,
            ),
        )

    db.commit()
    row = db.fetchone(
        "SELECT * FROM operator_plans WHERE operator = ? AND plan_type = ? AND circle = ? AND plan_name = ?",
        (operator, plan_type, circle, plan_name),
    )
    return format_plan_row(row) if row else {}


def check_official_urls_reachability(timeout_s: float = 8.0) -> list[dict[str, Any]]:
    """Lightweight HEAD/GET availability check for official operator pages.

    NOTE: This does NOT scrape protected plan tables or bypass access controls;
    it only records HTTP reachability and timestamp for transparency.
    """
    sources = load_official_sources().get("operators", {})
    results: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc)
    for op_name, info in sources.items():
        url = info.get("prepaid_plans_url") or info.get("official_site")
        status_code = None
        reachable = False
        err = None
        try:
            resp = requests.head(url, timeout=timeout_s, allow_redirects=True)
            status_code = resp.status_code
            reachable = 200 <= resp.status_code < 400
        except requests.RequestException as exc:
            err = exc.__class__.__name__
        results.append(
            {
                "operator": op_name,
                "url": url,
                "reachable": reachable,
                "http_status": status_code,
                "checked_at": now.isoformat(),
                "error": err,
            }
        )
    return results
