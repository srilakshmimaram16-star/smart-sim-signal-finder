"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_int(value: str | None, default: int) -> int:
    if value is None or not str(value).strip():
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _as_float(value: str | None, default: float) -> float:
    if value is None or not str(value).strip():
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _normalize_database_url(raw_url: str | None) -> str:
    """Normalize Render PostgreSQL URLs and relative SQLite paths."""
    if not raw_url or not raw_url.strip():
        instance_dir = BASE_DIR / "instance"
        instance_dir.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(instance_dir / 'smart_sim.db').as_posix()}"

    url = raw_url.strip()
    # Render sometimes emits postgres://; SQLAlchemy 2 expects postgresql+psycopg://
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url.startswith("postgresql://") and "+psycopg" not in url:
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    elif url.startswith("sqlite:///") and not url.startswith("sqlite:////"):
        rel_path = url[len("sqlite:///") :]
        # Keep :memory: intact
        if rel_path == ":memory:":
            return url
        if not Path(rel_path).is_absolute():
            abs_path = (BASE_DIR / rel_path).resolve()
            abs_path.parent.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{abs_path.as_posix()}"
    return url


class Config:
    BASE_DIR = BASE_DIR
    SECRET_KEY = os.getenv("SECRET_KEY") or os.urandom(32).hex()
    DEBUG = _as_bool(os.getenv("FLASK_DEBUG"), False)

    # Database (SQLite local default or PostgreSQL URL on Render)
    SQLALCHEMY_DATABASE_URI = _normalize_database_url(os.getenv("DATABASE_URL"))
    DATABASE_URL = SQLALCHEMY_DATABASE_URI

    # Security & limits
    ADMIN_API_TOKEN = os.getenv("ADMIN_API_TOKEN", "").strip()
    REQUEST_TIMEOUT_S = _as_float(os.getenv("REQUEST_TIMEOUT_S"), 12.0)
    RATE_LIMIT_PER_MINUTE = _as_int(os.getenv("RATE_LIMIT_PER_MINUTE"), 60)
    MAX_CONTENT_LENGTH = _as_int(os.getenv("MAX_CONTENT_LENGTH_MB"), 5) * 1024 * 1024
    CONSENT_RETENTION_DAYS = _as_int(os.getenv("CONSENT_RETENTION_DAYS"), 180)
    CORS_ALLOWED_ORIGINS = [
        o.strip() for o in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",") if o.strip()
    ]

    # Supported values
    SUPPORTED_OPERATORS = ("Jio", "Airtel", "Vi", "BSNL")
    SUPPORTED_LANGUAGES = ("te", "en", "hi")
    SUPPORTED_RADII_M = (500, 1000, 2000, 5000)

    # Coverage provider
    COVERAGE_PROVIDER = os.getenv("COVERAGE_PROVIDER", "database").strip().lower()
    OPENCELLID_API_KEY = os.getenv("OPENCELLID_API_KEY", "").strip()
    OPENCELLID_BASE_URL = os.getenv("OPENCELLID_BASE_URL", "https://opencellid.org").rstrip("/")
    ENABLE_DEMO_DATA = _as_bool(os.getenv("ENABLE_DEMO_DATA"), False)
    COVERAGE_STALE_DAYS = _as_int(os.getenv("COVERAGE_STALE_DAYS"), 90)
    PLAN_STALE_DAYS = _as_int(os.getenv("PLAN_STALE_DAYS"), 14)

    # Routing provider
    ROUTING_PROVIDER = os.getenv("ROUTING_PROVIDER", "none").strip().lower()
    ORS_API_KEY = os.getenv("ORS_API_KEY", "").strip()
    OSRM_BASE_URL = os.getenv("OSRM_BASE_URL", "").strip().rstrip("/")

    # Navigation thresholds
    OFF_ROUTE_THRESHOLD_M = _as_float(os.getenv("OFF_ROUTE_THRESHOLD_M"), 45.0)
    ROUTE_RECALC_COOLDOWN_S = _as_int(os.getenv("ROUTE_RECALC_COOLDOWN_S"), 25)
    ARRIVAL_THRESHOLD_M = _as_float(os.getenv("ARRIVAL_THRESHOLD_M"), 25.0)
    POOR_GPS_ACCURACY_M = _as_float(os.getenv("POOR_GPS_ACCURACY_M"), 40.0)

    # LLM provider (backend only)
    LLM_PROVIDER = os.getenv("LLM_PROVIDER", "none").strip().lower()
    LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
    LLM_MODEL = os.getenv("LLM_MODEL", "").strip()
    LLM_BASE_URL = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
