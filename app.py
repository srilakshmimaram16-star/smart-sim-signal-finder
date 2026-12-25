"""Smart SIM Signal Finder — Flask backend and PWA server."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, make_response, render_template, request, send_from_directory

from config import Config
from migrations.init_db import init_database
from models import db
from models.entities import format_coverage_row, format_measurement_row
from providers.coverage_provider import build_coverage_provider
from providers.llm_provider import build_llm_provider
from providers.routing_provider import build_routing_provider
from services.ai_agent import handle_chat
from services.coverage import (
    import_coverage_csv_text,
    moderate_measurement,
    purge_old_measurements,
    save_consented_measurements,
    search_nearby_coverage,
)
from services.geolocation import (
    normalize_language,
    normalize_operator,
    validate_coordinates,
    validate_radius,
)
from services.operator_plans import (
    check_official_urls_reachability,
    get_operator_plans,
    upsert_verified_plan,
)
from services.routing import calculate_walking_route
from services.security import rate_limit, require_admin


def create_app(test_config: dict[str, Any] | None = None, run_init: bool = True) -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    db.init_app(app)

    if run_init:
        init_database(app, load_demo=False)

    # ------------------------------------------------------------------
    # Security Headers & Optional CORS
    # ------------------------------------------------------------------
    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        # Allow Geolocation, Microphone (optional voice input), and Sensors on same origin
        response.headers.setdefault(
            "Permissions-Policy",
            "geolocation=(self), microphone=(self), gyroscope=(self), magnetometer=(self), accelerometer=(self)",
        )
        allowed_origins = app.config.get("CORS_ALLOWED_ORIGINS") or []
        origin = request.headers.get("Origin", "")
        if origin and origin in allowed_origins:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-Admin-Token"
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        return response

    # ------------------------------------------------------------------
    # Error Handlers
    # ------------------------------------------------------------------
    @app.errorhandler(413)
    def handle_too_large(_err):
        return (
            jsonify(
                {
                    "error": "payload_too_large",
                    "message": "Uploaded file or request body exceeds the maximum allowed size.",
                }
            ),
            413,
        )

    @app.errorhandler(404)
    def handle_not_found(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "not_found", "message": "API endpoint not found."}), 404
        return render_template("index.html", app_config=_public_frontend_config(app)), 404

    @app.errorhandler(500)
    def handle_server_error(_err):
        db.rollback()
        return jsonify({"error": "internal_error", "message": "An unexpected server error occurred."}), 500

    # ------------------------------------------------------------------
    # Frontend & PWA Assets
    # ------------------------------------------------------------------
    @app.route("/")
    def index():
        return render_template("index.html", app_config=_public_frontend_config(app))

    @app.route("/service-worker.js")
    def service_worker():
        resp = make_response(send_from_directory(app.static_folder, "service-worker.js"))
        resp.headers["Content-Type"] = "application/javascript; charset=utf-8"
        resp.headers["Service-Worker-Allowed"] = "/"
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.route("/manifest.webmanifest")
    def manifest():
        resp = make_response(send_from_directory(app.static_folder, "manifest.webmanifest"))
        resp.headers["Content-Type"] = "application/manifest+json; charset=utf-8"
        return resp

    # ------------------------------------------------------------------
    # Public API Endpoints
    # ------------------------------------------------------------------
    @app.route("/api/health", methods=["GET"])
    def api_health():
        db_ok = True
        try:
            db.fetchone("SELECT 1 AS ok")
        except Exception:
            db_ok = False
        return (
            jsonify(
                {
                    "status": "ok" if db_ok else "degraded",
                    "service": "smart-sim-signal-finder",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "database_ok": db_ok,
                    "providers": {
                        "coverage": build_coverage_provider(app.config).status(),
                        "routing": build_routing_provider(app.config).status(),
                        "llm": build_llm_provider(app.config).status(),
                    },
                    "demo_mode_enabled": bool(app.config.get("ENABLE_DEMO_DATA", False)),
                    "admin_endpoints_enabled": bool(app.config.get("ADMIN_API_TOKEN")),
                }
            ),
            200 if db_ok else 503,
        )

    @app.route("/api/config", methods=["GET"])
    def api_public_config():
        return jsonify(_public_frontend_config(app))

    @app.route("/api/coverage/search", methods=["POST", "GET"])
    @rate_limit()
    def api_coverage_search():
        if request.method == "POST":
            payload = request.get_json(silent=True) or {}
        else:
            payload = request.args.to_dict()

        operator = normalize_operator(payload.get("operator"))
        if not operator:
            return (
                jsonify(
                    {
                        "error": "invalid_operator",
                        "message": "Select a valid operator: Jio, Airtel, Vi, or BSNL.",
                    }
                ),
                400,
            )

        try:
            lat, lon = validate_coordinates(payload.get("latitude"), payload.get("longitude"))
            radius_m = validate_radius(payload.get("radius_m", 1000))
        except ValueError as exc:
            return jsonify({"error": "invalid_parameters", "message": str(exc)}), 400

        raw_demo = payload.get("include_demo", False)
        include_demo = raw_demo is True or str(raw_demo).lower() in {"1", "true", "yes"}

        result = search_nearby_coverage(
            app_config=app.config,
            operator=operator,
            lat=lat,
            lon=lon,
            radius_m=radius_m,
            include_demo=include_demo,
        )
        return jsonify(result)

    @app.route("/api/coverage/saved", methods=["GET"])
    @rate_limit()
    def api_saved_coverage():
        """Return approved non-demo coverage records for offline area caching."""
        operator = normalize_operator(request.args.get("operator")) if request.args.get("operator") else None
        lat_arg = request.args.get("latitude")
        lon_arg = request.args.get("longitude")
        radius_arg = request.args.get("radius_m", "5000")
        include_demo = str(request.args.get("include_demo", "false")).lower() in {"1", "true", "yes"}
        allow_demo = bool(app.config.get("ENABLE_DEMO_DATA", False))

        if lat_arg is not None and lon_arg is not None and operator:
            try:
                lat, lon = validate_coordinates(lat_arg, lon_arg)
                radius_m = validate_radius(radius_arg)
            except ValueError as exc:
                return jsonify({"error": "invalid_parameters", "message": str(exc)}), 400
            data = search_nearby_coverage(
                app.config, operator, lat, lon, radius_m, include_demo=include_demo and allow_demo
            )
            return jsonify(
                {
                    "records": data["candidates"],
                    "operator": operator,
                    "is_demo_mode": data["is_demo_mode"],
                    "exported_at": datetime.now(timezone.utc).isoformat(),
                    "warning": data["note"],
                }
            )

        if operator:
            rows = db.fetchall(
                """
                SELECT * FROM coverage_records
                WHERE is_demo = 0
                  AND verified_status IN ('imported_admin', 'community_approved', 'provider_api')
                  AND operator = ?
                ORDER BY recorded_at DESC
                LIMIT 250
                """,
                (operator,),
            )
        else:
            rows = db.fetchall(
                """
                SELECT * FROM coverage_records
                WHERE is_demo = 0
                  AND verified_status IN ('imported_admin', 'community_approved', 'provider_api')
                ORDER BY recorded_at DESC
                LIMIT 250
                """
            )
        return jsonify(
            {
                "records": [format_coverage_row(r) for r in rows],
                "operator": operator,
                "is_demo_mode": False,
                "exported_at": datetime.now(timezone.utc).isoformat(),
                "warning": (
                    "Saved records represent historical/predicted points, never live SIM service confirmation."
                ),
            }
        )

    @app.route("/api/route/walk", methods=["POST"])
    @rate_limit()
    def api_walk_route():
        payload = request.get_json(silent=True) or {}
        try:
            start_lat, start_lon = validate_coordinates(payload.get("start_lat"), payload.get("start_lon"))
            end_lat, end_lon = validate_coordinates(payload.get("end_lat"), payload.get("end_lon"))
        except ValueError as exc:
            return jsonify({"error": "invalid_coordinates", "message": str(exc)}), 400

        route = calculate_walking_route(app.config, start_lat, start_lon, end_lat, end_lon)
        status_code = 200 if route["status"] == "ok" else 503
        return jsonify(route), status_code

    @app.route("/api/ai/chat", methods=["POST"])
    @rate_limit(max_per_minute=30)
    def api_ai_chat():
        payload = request.get_json(silent=True) or {}
        message = str(payload.get("message", "")).strip()
        if not message:
            return jsonify({"error": "empty_message", "message": "Please enter a question."}), 400
        if len(message) > 1500:
            return jsonify({"error": "message_too_long", "message": "Message must be 1500 characters or fewer."}), 400

        language = normalize_language(payload.get("language"))
        operator = normalize_operator(payload.get("operator")) if payload.get("operator") else None
        circle = str(payload.get("circle", "")).strip()[:64] or None
        coverage_context = payload.get("coverage_context") if isinstance(payload.get("coverage_context"), dict) else None
        nav_context = payload.get("nav_context") if isinstance(payload.get("nav_context"), dict) else None

        result = handle_chat(
            app_config=app.config,
            message=message,
            language=language,
            selected_operator=operator,
            circle=circle,
            coverage_context=coverage_context,
            nav_context=nav_context,
        )
        return jsonify(result)

    @app.route("/api/plans", methods=["GET"])
    @rate_limit()
    def api_plans():
        op_raw = request.args.get("operator")
        operator = None
        if op_raw and op_raw.lower() != "all":
            operator = normalize_operator(op_raw)
            if not operator:
                return jsonify({"error": "invalid_operator", "message": "Choose Jio, Airtel, Vi, or BSNL."}), 400
        plan_type = request.args.get("plan_type", "").lower().strip() or None
        circle = request.args.get("circle", "").strip() or None
        stale_days = int(app.config.get("PLAN_STALE_DAYS", 14))
        return jsonify(get_operator_plans(operator=operator, plan_type=plan_type, circle=circle, stale_days=stale_days))

    @app.route("/api/measurements/upload", methods=["POST"])
    @rate_limit(max_per_minute=20)
    def api_upload_measurements():
        payload = request.get_json(silent=True) or {}
        measurements = payload.get("measurements")
        try:
            summary = save_consented_measurements(measurements)
        except ValueError as exc:
            return jsonify({"error": "invalid_measurements", "message": str(exc)}), 400
        return jsonify(summary), 201 if summary["accepted_pending_moderation"] > 0 else 200

    # ------------------------------------------------------------------
    # Admin Endpoints (Protected by ADMIN_API_TOKEN)
    # ------------------------------------------------------------------
    @app.route("/api/admin/coverage/import", methods=["POST"])
    @require_admin
    def api_admin_import_csv():
        is_demo = False
        csv_text = ""
        if "file" in request.files:
            uploaded = request.files["file"]
            if not uploaded or not uploaded.filename:
                return jsonify({"error": "missing_file", "message": "No CSV file uploaded."}), 400
            raw_bytes = uploaded.read()
            try:
                csv_text = raw_bytes.decode("utf-8")
            except UnicodeDecodeError:
                return jsonify({"error": "invalid_encoding", "message": "CSV file must be UTF-8 encoded."}), 400
            is_demo = str(request.form.get("is_demo", "false")).lower() in {"1", "true", "yes"}
        else:
            payload = request.get_json(silent=True) or {}
            csv_text = str(payload.get("csv_text", ""))
            is_demo = payload.get("is_demo") is True

        try:
            result = import_coverage_csv_text(csv_text, is_demo=is_demo)
        except ValueError as exc:
            return jsonify({"error": "invalid_csv", "message": str(exc)}), 400
        return jsonify(result), 201

    @app.route("/api/admin/measurements", methods=["GET"])
    @require_admin
    def api_admin_list_measurements():
        status = request.args.get("status", "pending").lower().strip()
        if status in {"pending", "approved", "rejected"}:
            rows = db.fetchall(
                "SELECT * FROM consented_measurements WHERE moderation_status = ? ORDER BY created_at DESC LIMIT 200",
                (status,),
            )
        else:
            rows = db.fetchall(
                "SELECT * FROM consented_measurements ORDER BY created_at DESC LIMIT 200"
            )
        return jsonify({"measurements": [format_measurement_row(r) for r in rows]})

    @app.route("/api/admin/measurements/<int:measurement_id>/moderate", methods=["POST"])
    @require_admin
    def api_admin_moderate_measurement(measurement_id: int):
        payload = request.get_json(silent=True) or {}
        decision = str(payload.get("decision", "")).lower().strip()
        try:
            result = moderate_measurement(measurement_id, decision)
        except LookupError as exc:
            return jsonify({"error": "not_found", "message": str(exc)}), 404
        except ValueError as exc:
            return jsonify({"error": "invalid_decision", "message": str(exc)}), 400
        return jsonify(result)

    @app.route("/api/admin/measurements/purge", methods=["POST"])
    @require_admin
    def api_admin_purge_measurements():
        retention = int(app.config.get("CONSENT_RETENTION_DAYS", 180))
        deleted = purge_old_measurements(retention)
        return jsonify({"deleted": deleted, "retention_days": retention})

    @app.route("/api/admin/plans/upsert", methods=["POST"])
    @require_admin
    def api_admin_upsert_plan():
        payload = request.get_json(silent=True) or {}
        try:
            plan = upsert_verified_plan(payload)
        except ValueError as exc:
            return jsonify({"error": "invalid_plan", "message": str(exc)}), 400
        return jsonify({"plan": plan}), 201

    @app.route("/api/admin/plans/check-sources", methods=["POST"])
    @require_admin
    def api_admin_check_plan_sources():
        timeout_s = float(app.config.get("REQUEST_TIMEOUT_S", 8.0))
        return jsonify({"results": check_official_urls_reachability(timeout_s=min(timeout_s, 10.0))})

    return app


def _public_frontend_config(app: Flask) -> dict[str, Any]:
    return {
        "supported_operators": list(app.config["SUPPORTED_OPERATORS"]),
        "supported_languages": list(app.config["SUPPORTED_LANGUAGES"]),
        "supported_radii_m": list(app.config["SUPPORTED_RADII_M"]),
        "demo_mode_enabled": bool(app.config.get("ENABLE_DEMO_DATA", False)),
        "coverage_provider": app.config.get("COVERAGE_PROVIDER", "database"),
        "routing_configured": build_routing_provider(app.config).status().get("configured", False),
        "routing_provider": app.config.get("ROUTING_PROVIDER", "none"),
        "llm_configured": build_llm_provider(app.config).status().get("configured", False),
        "llm_provider": app.config.get("LLM_PROVIDER", "none"),
        "thresholds": {
            "off_route_m": float(app.config.get("OFF_ROUTE_THRESHOLD_M", 45.0)),
            "recalc_cooldown_s": int(app.config.get("ROUTE_RECALC_COOLDOWN_S", 25)),
            "arrival_m": float(app.config.get("ARRIVAL_THRESHOLD_M", 25.0)),
            "poor_gps_accuracy_m": float(app.config.get("POOR_GPS_ACCURACY_M", 40.0)),
        },
        "coverage_stale_days": int(app.config.get("COVERAGE_STALE_DAYS", 90)),
        "plan_stale_days": int(app.config.get("PLAN_STALE_DAYS", 14)),
    }


app = create_app()


if __name__ == "__main__":
    import os

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "5000"))
    app.run(host=host, port=port, debug=Config.DEBUG)
