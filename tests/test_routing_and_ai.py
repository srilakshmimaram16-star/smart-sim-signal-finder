"""Tests for pedestrian routing (success & failure), AI fallback, and plan staleness."""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from models import db
from services.ai_agent import handle_chat
from services.operator_plans import get_operator_plans, upsert_verified_plan
from services.routing import calculate_walking_route


def test_routing_unconfigured_never_fabricates_route(app):
    res = calculate_walking_route(app.config, 17.44, 78.38, 17.45, 78.39)
    assert res["status"] == "route_unavailable"
    assert res["geometry_latlon"] is None
    assert res["straight_line_distance_m"] > 1000
    assert "do NOT assume a safe walkable path" in res["warning"]


def test_routing_ors_success_mocked(app):
    app.config["ROUTING_PROVIDER"] = "ors"
    app.config["ORS_API_KEY"] = "fake-key-for-mock-test"
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "features": [
            {
                "geometry": {
                    "coordinates": [[78.380, 17.440], [78.382, 17.441], [78.385, 17.443]]
                },
                "properties": {
                    "summary": {"distance": 620.5, "duration": 495.0},
                    "segments": [
                        {
                            "steps": [
                                {"instruction": "Turn right onto Main Rd", "distance": 220, "duration": 180, "way_points": [0, 1]}
                            ]
                        }
                    ],
                },
            }
        ]
    }
    with patch("providers.routing_provider.requests.post", return_value=mock_resp):
        res = calculate_walking_route(app.config, 17.440, 78.380, 17.443, 78.385)
    assert res["status"] == "ok"
    assert res["distance_m"] == 620.5
    assert len(res["geometry_latlon"]) == 3
    assert res["geometry_latlon"][0] == [17.440, 78.380]


def test_ai_fallback_multilingual_and_llm_failure(app):
    for lang in ("en", "te", "hi"):
        out = handle_chat(app.config, "Where should I walk? No signal.", language=lang, selected_operator="Jio")
        assert out["fallback_used"] is True
        assert out["language"] == lang
        assert len(out["sources"]) >= 1

    # Simulate LLM failure -> gracefully falls back to FAQ without fabricating
    app.config["LLM_PROVIDER"] = "gemini"
    app.config["LLM_API_KEY"] = "fake-key"
    bad_resp = MagicMock()
    bad_resp.status_code = 500
    with patch("providers.llm_provider.requests.post", return_value=bad_resp):
        out = handle_chat(app.config, "Tell me BSNL recharge plans", language="en", selected_operator="BSNL")
    assert out["fallback_used"] is True
    assert "cannot verify live recharge prices" in out["reply"].lower()


def test_current_and_stale_plans(app):
    fresh = upsert_verified_plan(
        {
            "operator": "Airtel",
            "plan_type": "prepaid",
            "circle": "AP & TS",
            "plan_name": "Verified Test Plan",
            "price_inr": 299,
            "validity_days": 28,
            "source_url": "https://www.airtel.in/recharge-online",
            "mark_verified": True,
        }
    )
    assert fresh["verification_status"] == "verified"
    assert fresh["is_stale"] is False

    # Backdate last_verified_at by 30 days (>14 stale threshold)
    stale_dt = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    db.execute(
        "UPDATE operator_plans SET last_verified_at = ? WHERE id = ?",
        (stale_dt, fresh["id"]),
    )
    db.commit()

    payload = get_operator_plans(operator="Airtel", stale_days=14)
    stale_match = next(p for p in payload["plans"] if p["id"] == fresh["id"])
    assert stale_match["verification_status"] == "stale"
    assert stale_match["is_stale"] is True
