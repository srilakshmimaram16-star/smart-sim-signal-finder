"""Tests for coverage search, CSV validation, deduplication, and demo isolation."""

from datetime import datetime, timezone

from services.coverage import import_coverage_csv_text, search_nearby_coverage


def test_no_coverage_data_returns_honest_empty(app):
    res = search_nearby_coverage(app.config, "Jio", 17.445, 78.385, 1000, include_demo=False)
    assert res["status"] == "no_data"
    assert res["candidates"] == []
    assert res["recommended_id"] is None


def test_all_four_operators_and_csv_import(app):
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    csv_text = (
        "operator,latitude,longitude,coverage_type,signal_dbm,service_status,source,recorded_at,accuracy_m,landmark\n"
        f"Jio,17.4455,78.3855,measured,-88,IN_SERVICE,Field Survey,{now_iso},10,Main Road\n"
        f"Airtel,17.4458,78.3852,predicted,,UNKNOWN,Operator Map Import,{now_iso},20,Bus Stop\n"
        f"Vi,17.4460,78.3850,measured,-95,IN_SERVICE,Field Survey,{now_iso},12,Market\n"
        f"BSNL,17.4462,78.3848,tower_reference,,UNKNOWN,Approved Tower CSV,{now_iso},40,Hilltop\n"
        f"Jio,17.4451,78.3851,measured,-118,OUT_OF_SERVICE,Field Survey,{now_iso},10,Basement\n"
        f"BadOp,17.44,78.38,measured,-90,IN_SERVICE,Field Survey,{now_iso},10,Invalid\n"
    )
    summary = import_coverage_csv_text(csv_text, is_demo=False)
    assert summary["imported"] == 5
    assert len(summary["errors"]) == 1

    # Duplicate import is skipped cleanly
    dup = import_coverage_csv_text(csv_text, is_demo=False)
    assert dup["imported"] == 0
    assert dup["skipped_duplicates"] == 5

    for op in ("Jio", "Airtel", "Vi", "BSNL"):
        res = search_nearby_coverage(app.config, op, 17.4450, 78.3850, 1000, include_demo=False)
        assert res["status"] == "ok"
        assert len(res["candidates"]) >= 1

    # Jio should prefer IN_SERVICE over closer OUT_OF_SERVICE point
    jio_res = search_nearby_coverage(app.config, "Jio", 17.4450, 78.3850, 1000, include_demo=False)
    rec = next(c for c in jio_res["candidates"] if c["id"] == jio_res["recommended_id"])
    assert rec["service_status"] == "IN_SERVICE"


def test_demo_data_is_strictly_isolated(demo_app):
    # Normal query MUST NOT return synthetic demo records!
    normal = search_nearby_coverage(demo_app.config, "Jio", 17.4450, 78.3850, 5000, include_demo=False)
    assert normal["status"] == "no_data"
    assert normal["candidates"] == []

    # Explicit demo query returns ONLY demo rows and flags them loudly
    demo = search_nearby_coverage(demo_app.config, "Jio", 17.4450, 78.3850, 5000, include_demo=True)
    assert demo["status"] == "demo_data"
    assert demo["is_demo_mode"] is True
    assert all(c["is_demo"] is True for c in demo["candidates"])
    assert any("DEMO" in w for w in demo["warnings"])


def test_demo_flag_blocked_when_disabled(app):
    res = search_nearby_coverage(app.config, "Jio", 17.4450, 78.3850, 5000, include_demo=True)
    assert res["is_demo_mode"] is False
    assert any("disabled" in w.lower() for w in res["warnings"])


def test_opencellid_bbox_clamped_for_large_radius():
    from unittest.mock import MagicMock, patch
    from providers.coverage_provider import OpenCelliDProvider

    provider = OpenCelliDProvider(api_key="test-key")
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "cells": [
            {"mcc": 405, "mnc": 854, "lat": 17.4455, "lon": 78.3855, "cellid": 123, "radio": "LTE", "range": 500}
        ]
    }
    with patch("providers.coverage_provider.requests.get", return_value=mock_resp) as mock_get:
        results, warnings = provider.search("Jio", 17.4450, 78.3850, 5000)

    assert len(results) == 1
    assert results[0]["coverage_type"] == "tower_reference"
    assert any("950 m" in w for w in warnings)
    sent_bbox = mock_get.call_args.kwargs["params"]["BBOX"].split(",")
    lat_span = float(sent_bbox[2]) - float(sent_bbox[0])
    # ~1.9 km span (~0.017 deg), well below OpenCelliD 4M sq m limit
    assert lat_span < 0.02

