"""Unit tests for geolocation math, validation, and off-route distance."""

import pytest

from services.geolocation import (
    bearing_degrees,
    cardinal_direction,
    distance_to_route_m,
    haversine_m,
    normalize_language,
    normalize_operator,
    validate_coordinates,
    validate_radius,
)


def test_operator_normalization():
    assert normalize_operator("jio") == "Jio"
    assert normalize_operator("Reliance Jio") == "Jio"
    assert normalize_operator("airtel") == "Airtel"
    assert normalize_operator("Vodafone Idea") == "Vi"
    assert normalize_operator("bsnl mobile") == "BSNL"
    assert normalize_operator("UnknownCarrier") is None


def test_language_normalization():
    assert normalize_language("te-IN") == "te"
    assert normalize_language("hi-IN") == "hi"
    assert normalize_language("en-IN") == "en"
    assert normalize_language("fr-FR") == "en"


def test_validate_coordinates_rejects_bad_values():
    assert validate_coordinates(17.44, 78.38) == (17.44, 78.38)
    with pytest.raises(ValueError):
        validate_coordinates(95, 78)
    with pytest.raises(ValueError):
        validate_coordinates(17, 190)
    with pytest.raises(ValueError):
        validate_coordinates("nan", 78)
    with pytest.raises(ValueError):
        validate_coordinates("abc", 78)


def test_validate_radius():
    assert validate_radius(500) == 500
    assert validate_radius("2000") == 2000
    with pytest.raises(ValueError):
        validate_radius(10)
    with pytest.raises(ValueError):
        validate_radius(99999)


def test_haversine_and_bearing():
    dist = haversine_m(17.4400, 78.3800, 17.4490, 78.3800)
    assert 980 <= dist <= 1020
    brng = bearing_degrees(17.4400, 78.3800, 17.4490, 78.3800)
    assert brng < 2 or brng > 358
    assert cardinal_direction(brng) == "N"


def test_off_route_detection():
    route = [[17.4400, 78.3800], [17.4450, 78.3800]]
    on_route_dist = distance_to_route_m(17.4425, 78.38005, route)
    off_route_dist = distance_to_route_m(17.4425, 78.3812, route)
    assert on_route_dist < 10
    assert off_route_dist > 100
