"""Pruebas de la referencia geográfica y los puntos climáticos."""
import math

import pandas as pd
import pytest
from shapely.geometry import Point

from src.geography.divisions import (
    load_divisions,
    spherical_area_km2,
    weather_points,
)

SCOPE_COUNTRIES = {
    "MEX", "GTM", "BLZ", "SLV", "HND", "NIC", "CRI", "PAN", "COL", "VEN",
    "GUY", "SUR", "GUF", "ECU", "PER", "BOL", "BRA", "PRY", "URY", "ARG",
    "CHL", "CUB", "HTI", "DOM", "JAM", "PRI", "TTO", "BHS", "BRB", "LCA",
    "VCT", "GRD", "ATG", "DMA", "KNA", "GLP", "MTQ", "ABW", "CUW",
}


@pytest.fixture(scope="module")
def divisions():
    return load_divisions()


@pytest.fixture(scope="module")
def weather(divisions):
    return weather_points(divisions)


def test_reference_has_expected_divisions_and_unique_ids(divisions):
    assert len(divisions) == 563
    assert list(divisions.columns) == [
        "division_id",
        "country_code",
        "country_name",
        "division_name",
        "area_km2",
        "geometry",
    ]
    assert divisions["division_id"].is_unique
    assert (divisions["division_id"].str.len() > 0).all()
    assert (divisions["division_name"].str.strip() != "").all()
    assert (divisions["country_name"].str.strip() != "").all()
    assert (divisions["area_km2"] > 0).all()
    assert set(divisions["country_code"]) == SCOPE_COUNTRIES
    assert 20_000_000 < divisions["area_km2"].sum() < 21_000_000
    assert divisions["geometry"].map(lambda geom: geom.is_valid and not geom.is_empty).all()
    assert all(
        abs(spherical_area_km2(row.geometry) - row.area_km2) / row.area_km2 < 0.01
        for row in divisions.itertuples(index=False)
    )


def test_weather_points_are_deterministic_and_inside_divisions(divisions, weather):
    assert list(weather.columns) == ["point_id", "division_id", "latitude", "longitude"]
    assert weather["point_id"].is_unique
    assert set(weather["division_id"]) == set(divisions["division_id"])
    pd.testing.assert_frame_equal(weather, weather_points(divisions))
    shuffled = divisions.iloc[::-1].reset_index(drop=True)
    pd.testing.assert_frame_equal(weather, weather_points(shuffled))

    expected_counts = {
        row.division_id: max(1, math.ceil(row.area_km2 / 100_000))
        for row in divisions.itertuples(index=False)
    }
    assert weather["division_id"].value_counts().to_dict() == expected_counts
    assert len(weather) == sum(expected_counts.values())

    geometries = divisions.set_index("division_id")["geometry"]
    for row in weather.itertuples(index=False):
        point = Point(row.longitude, row.latitude)
        assert geometries.loc[row.division_id].contains(point)


def test_amazonas_has_multiple_spread_points(weather):
    amazonas = weather[weather["division_id"] == "BR-AM"]
    assert len(amazonas) > 1
    assert len(amazonas) == 16
    assert amazonas["latitude"].max() - amazonas["latitude"].min() > 5
    points = [
        Point(row.longitude, row.latitude) for row in amazonas.itertuples(index=False)
    ]
    min_distance = min(
        points[i].distance(points[j])
        for i in range(len(points))
        for j in range(i + 1, len(points))
    )
    assert min_distance > 1.0
