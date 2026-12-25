"""Idempotent database initialization and migration runner (SQLite & PostgreSQL).

Usage:
    python migrations/init_db.py
    python migrations/init_db.py --load-demo   # ONLY for local testing; marks rows DEMO!
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import Config
from models import db
from models.entities import utc_now_iso


SQLITE_DDL = [
    """
    CREATE TABLE IF NOT EXISTS schema_migrations (
        version TEXT PRIMARY KEY,
        description TEXT NOT NULL,
        applied_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS coverage_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        operator TEXT NOT NULL,
        latitude REAL NOT NULL,
        longitude REAL NOT NULL,
        coverage_type TEXT NOT NULL,
        signal_dbm REAL,
        service_status TEXT,
        source TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        accuracy_m REAL,
        landmark TEXT,
        verified_status TEXT NOT NULL DEFAULT 'imported_admin',
        is_demo INTEGER NOT NULL DEFAULT 0,
        dedup_hash TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_cov_op_coords ON coverage_records (operator, latitude, longitude)",
    "CREATE INDEX IF NOT EXISTS ix_cov_demo_ver ON coverage_records (is_demo, verified_status)",
    """
    CREATE TABLE IF NOT EXISTS operator_plans (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        operator TEXT NOT NULL,
        plan_type TEXT NOT NULL DEFAULT 'prepaid',
        circle TEXT NOT NULL DEFAULT 'All India (verify circle)',
        plan_name TEXT NOT NULL,
        price_inr INTEGER,
        validity_days INTEGER,
        daily_data_gb REAL,
        total_data_gb REAL,
        voice_sms_notes TEXT,
        tech_tags TEXT,
        source_url TEXT NOT NULL,
        retrieved_at TEXT,
        last_verified_at TEXT,
        verification_status TEXT NOT NULL DEFAULT 'needs_verification',
        notes TEXT,
        updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_plans_op_type ON operator_plans (operator, plan_type, circle)",
    """
    CREATE TABLE IF NOT EXISTS consented_measurements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        anonymous_session_id TEXT NOT NULL,
        operator TEXT NOT NULL,
        latitude REAL NOT NULL,
        longitude REAL NOT NULL,
        gps_accuracy_m REAL NOT NULL,
        signal_dbm REAL,
        rsrp_dbm REAL,
        rsrq_db REAL,
        network_type TEXT,
        service_state TEXT NOT NULL,
        is_roaming INTEGER,
        recorded_at TEXT NOT NULL,
        consent_confirmed INTEGER NOT NULL DEFAULT 0,
        moderation_status TEXT NOT NULL DEFAULT 'pending',
        dedup_hash TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_meas_mod_status ON consented_measurements (moderation_status)",
]

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS schema_migrations (
        version VARCHAR(64) PRIMARY KEY,
        description VARCHAR(255) NOT NULL,
        applied_at TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS coverage_records (
        id SERIAL PRIMARY KEY,
        operator VARCHAR(16) NOT NULL,
        latitude DOUBLE PRECISION NOT NULL,
        longitude DOUBLE PRECISION NOT NULL,
        coverage_type VARCHAR(32) NOT NULL,
        signal_dbm DOUBLE PRECISION,
        service_status VARCHAR(32),
        source VARCHAR(120) NOT NULL,
        recorded_at TIMESTAMPTZ NOT NULL,
        accuracy_m DOUBLE PRECISION,
        landmark VARCHAR(160),
        verified_status VARCHAR(32) NOT NULL DEFAULT 'imported_admin',
        is_demo INTEGER NOT NULL DEFAULT 0,
        dedup_hash VARCHAR(64) NOT NULL UNIQUE,
        created_at TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_cov_op_coords ON coverage_records (operator, latitude, longitude)",
    "CREATE INDEX IF NOT EXISTS ix_cov_demo_ver ON coverage_records (is_demo, verified_status)",
    """
    CREATE TABLE IF NOT EXISTS operator_plans (
        id SERIAL PRIMARY KEY,
        operator VARCHAR(16) NOT NULL,
        plan_type VARCHAR(16) NOT NULL DEFAULT 'prepaid',
        circle VARCHAR(64) NOT NULL DEFAULT 'All India (verify circle)',
        plan_name VARCHAR(160) NOT NULL,
        price_inr INTEGER,
        validity_days INTEGER,
        daily_data_gb DOUBLE PRECISION,
        total_data_gb DOUBLE PRECISION,
        voice_sms_notes TEXT,
        tech_tags VARCHAR(64),
        source_url VARCHAR(500) NOT NULL,
        retrieved_at TIMESTAMPTZ,
        last_verified_at TIMESTAMPTZ,
        verification_status VARCHAR(32) NOT NULL DEFAULT 'needs_verification',
        notes TEXT,
        updated_at TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_plans_op_type ON operator_plans (operator, plan_type, circle)",
    """
    CREATE TABLE IF NOT EXISTS consented_measurements (
        id SERIAL PRIMARY KEY,
        anonymous_session_id VARCHAR(64) NOT NULL,
        operator VARCHAR(16) NOT NULL,
        latitude DOUBLE PRECISION NOT NULL,
        longitude DOUBLE PRECISION NOT NULL,
        gps_accuracy_m DOUBLE PRECISION NOT NULL,
        signal_dbm DOUBLE PRECISION,
        rsrp_dbm DOUBLE PRECISION,
        rsrq_db DOUBLE PRECISION,
        network_type VARCHAR(32),
        service_state VARCHAR(32) NOT NULL,
        is_roaming INTEGER,
        recorded_at TIMESTAMPTZ NOT NULL,
        consent_confirmed INTEGER NOT NULL DEFAULT 0,
        moderation_status VARCHAR(20) NOT NULL DEFAULT 'pending',
        dedup_hash VARCHAR(64) NOT NULL UNIQUE,
        created_at TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_meas_mod_status ON consented_measurements (moderation_status)",
]


def seed_official_plan_references() -> int:
    """Create official operator portal reference rows with NULL prices (never fake prices)."""
    sources_path = ROOT_DIR / "data" / "official_sources.json"
    if not sources_path.exists():
        return 0
    data = json.loads(sources_path.read_text(encoding="utf-8"))
    operators = data.get("operators", {})
    added = 0
    now = utc_now_iso()
    for op_name, info in operators.items():
        for plan_type, url_key, label in (
            ("prepaid", "prepaid_plans_url", f"{op_name} Official Prepaid Plans"),
            ("postpaid", "postpaid_plans_url", f"{op_name} Official Postpaid Plans"),
        ):
            existing = db.fetchone(
                "SELECT id FROM operator_plans WHERE operator = ? AND plan_type = ? AND plan_name = ?",
                (op_name, plan_type, label),
            )
            if existing:
                continue
            db.execute(
                """
                INSERT INTO operator_plans (
                    operator, plan_type, circle, plan_name, price_inr, validity_days,
                    daily_data_gb, total_data_gb, voice_sms_notes, tech_tags, source_url,
                    retrieved_at, last_verified_at, verification_status, notes, updated_at
                ) VALUES (?, ?, ?, ?, NULL, NULL, NULL, NULL, NULL, ?, ?, NULL, NULL, 'needs_verification', ?, ?)
                """,
                (
                    op_name,
                    plan_type,
                    "All India (verify circle)",
                    label,
                    ", ".join(info.get("technologies", [])),
                    info.get(url_key) or info.get("official_site", ""),
                    (
                        "Official operator portal link only. Exact prices, validity, and benefits "
                        "vary by telecom circle and change frequently; verify on the official site."
                    ),
                    now,
                ),
            )
            added += 1
    return added


def init_database(app, load_demo: bool = False) -> dict:
    with app.app_context():
        ddl_list = POSTGRES_DDL if db.is_postgres() else SQLITE_DDL
        for stmt in ddl_list:
            db.execute(stmt)
        db.commit()

        applied_rows = db.fetchall("SELECT version FROM schema_migrations")
        applied = {r["version"] for r in applied_rows}
        new_migrations: list[str] = []
        now = utc_now_iso()

        if "001_initial_schema" not in applied:
            db.execute(
                "INSERT INTO schema_migrations (version, description, applied_at) VALUES (?, ?, ?)",
                (
                    "001_initial_schema",
                    "Create coverage_records, operator_plans, consented_measurements, schema_migrations tables.",
                    now,
                ),
            )
            new_migrations.append("001_initial_schema")

        seeded_refs = 0
        if "002_seed_official_plan_references" not in applied:
            seeded_refs = seed_official_plan_references()
            db.execute(
                "INSERT INTO schema_migrations (version, description, applied_at) VALUES (?, ?, ?)",
                (
                    "002_seed_official_plan_references",
                    "Seed official operator reference URL entries with NO fabricated prices.",
                    now,
                ),
            )
            new_migrations.append("002_seed_official_plan_references")

        db.commit()

        demo_result = None
        if load_demo:
            from services.coverage import import_coverage_csv_text

            demo_csv = ROOT_DIR / "data" / "demo" / "demo_coverage_hyderabad.csv"
            if demo_csv.exists():
                demo_result = import_coverage_csv_text(
                    demo_csv.read_text(encoding="utf-8"),
                    is_demo=True,
                )

        return {
            "database_backend": "postgresql" if db.is_postgres() else "sqlite",
            "new_migrations": new_migrations,
            "seeded_plan_references": seeded_refs,
            "demo_import": demo_result,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Initialize Smart SIM Signal Finder database.")
    parser.add_argument(
        "--load-demo",
        action="store_true",
        help="Also import clearly marked DEMO coverage rows (ONLY for testing, never real data).",
    )
    args = parser.parse_args()

    from app import create_app

    flask_app = create_app(run_init=False)
    summary = init_database(flask_app, load_demo=args.load_demo)
    print(json.dumps(summary, indent=2))
