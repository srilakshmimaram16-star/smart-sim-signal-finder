"""Flask API integration tests & production startup check."""

from datetime import datetime, timezone


def test_health_endpoint_and_index(client):
    r_home = client.get("/")
    assert r_home.status_code == 200
    assert b"Smart SIM Signal Finder" in r_home.data
    assert b"Live SIM status unavailable in browser" in r_home.data

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    data = r_health.get_json()
    assert data["status"] == "ok"
    assert data["database_ok"] is True


def test_coverage_search_validation(client):
    bad_op = client.post(
        "/api/coverage/search",
        json={"operator": "InvalidTelco", "latitude": 17.44, "longitude": 78.38, "radius_m": 1000},
    )
    assert bad_op.status_code == 400

    bad_coords = client.post(
        "/api/coverage/search",
        json={"operator": "Jio", "latitude": 999, "longitude": 78.38, "radius_m": 1000},
    )
    assert bad_coords.status_code == 400

    ok_empty = client.post(
        "/api/coverage/search",
        json={"operator": "BSNL", "latitude": 17.44, "longitude": 78.38, "radius_m": 1000},
    )
    assert ok_empty.status_code == 200
    assert ok_empty.get_json()["status"] == "no_data"


def test_admin_auth_protection(client):
    no_token = client.post("/api/admin/coverage/import", json={"csv_text": "a,b\n1,2"})
    assert no_token.status_code == 401

    wrong_token = client.post(
        "/api/admin/coverage/import",
        headers={"Authorization": "Bearer wrong-token"},
        json={"csv_text": "a,b\n1,2"},
    )
    assert wrong_token.status_code == 401

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    valid = client.post(
        "/api/admin/coverage/import",
        headers={"Authorization": "Bearer test-admin-secret-123"},
        json={
            "csv_text": (
                "operator,latitude,longitude,coverage_type,signal_dbm,service_status,source,recorded_at,accuracy_m,landmark\n"
                f"Airtel,17.445,78.385,measured,-84,IN_SERVICE,Admin Field Check,{now_iso},8,Station Road\n"
            )
        },
    )
    assert valid.status_code == 201
    assert valid.get_json()["imported"] == 1


def test_consented_measurement_upload_and_moderation(client):
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # Rejected without consent
    no_consent = client.post(
        "/api/measurements/upload",
        json={
            "measurements": [
                {
                    "anonymous_session_id": "sess-12345678",
                    "operator": "Jio",
                    "latitude": 17.445,
                    "longitude": 78.385,
                    "gps_accuracy_m": 10,
                    "service_state": "IN_SERVICE",
                    "recorded_at": now_iso,
                    "consent_confirmed": False,
                }
            ]
        },
    )
    assert no_consent.get_json()["accepted_pending_moderation"] == 0
    assert len(no_consent.get_json()["errors"]) == 1

    # Rejected if personal/subscriber IDs included
    bad_pii = client.post(
        "/api/measurements/upload",
        json={
            "measurements": [
                {
                    "anonymous_session_id": "sess-12345678",
                    "operator": "Jio",
                    "latitude": 17.445,
                    "longitude": 78.385,
                    "gps_accuracy_m": 10,
                    "service_state": "IN_SERVICE",
                    "recorded_at": now_iso,
                    "consent_confirmed": True,
                    "imsi": "1234567890",
                }
            ]
        },
    )
    assert bad_pii.get_json()["accepted_pending_moderation"] == 0

    # Valid consented upload
    ok = client.post(
        "/api/measurements/upload",
        json={
            "measurements": [
                {
                    "anonymous_session_id": "sess-12345678",
                    "operator": "Jio",
                    "latitude": 17.445,
                    "longitude": 78.385,
                    "gps_accuracy_m": 9.5,
                    "rsrp_dbm": -91,
                    "network_type": "4G_LTE",
                    "service_state": "IN_SERVICE",
                    "recorded_at": now_iso,
                    "consent_confirmed": True,
                }
            ]
        },
    )
    assert ok.status_code == 201
    assert ok.get_json()["accepted_pending_moderation"] == 1

    # Approve via admin endpoint -> promotes to searchable coverage record
    pending = client.get(
        "/api/admin/measurements?status=pending",
        headers={"Authorization": "Bearer test-admin-secret-123"},
    ).get_json()["measurements"]
    m_id = pending[0]["id"]

    mod = client.post(
        f"/api/admin/measurements/{m_id}/moderate",
        headers={"Authorization": "Bearer test-admin-secret-123"},
        json={"decision": "approved"},
    )
    assert mod.status_code == 200
    assert mod.get_json()["promoted_coverage_record"]["verified_status"] == "community_approved"

    search = client.post(
        "/api/coverage/search",
        json={"operator": "Jio", "latitude": 17.445, "longitude": 78.385, "radius_m": 500},
    ).get_json()
    assert search["status"] == "ok"
    assert len(search["candidates"]) == 1


def test_pwa_manifest_and_service_worker_served(client):
    m = client.get("/manifest.webmanifest")
    assert m.status_code == 200
    assert b"Smart SIM Signal Finder" in m.data

    sw = client.get("/service-worker.js")
    assert sw.status_code == 200
    assert sw.headers.get("Service-Worker-Allowed") == "/"


def test_plans_and_route_endpoints(client):
    plans = client.get("/api/plans?operator=Vi")
    assert plans.status_code == 200
    assert plans.get_json()["has_verified_prices"] is False

    route = client.post(
        "/api/route/walk",
        json={"start_lat": 17.44, "start_lon": 78.38, "end_lat": 17.45, "end_lon": 78.39},
    )
    assert route.status_code == 503
    assert route.get_json()["status"] == "route_unavailable"


def test_gunicorn_entrypoint_imports():
    import app as app_module

    assert app_module.app is not None
