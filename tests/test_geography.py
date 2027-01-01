"""Pruebas de referencia geográfica, puntos climáticos y asignación a divisiones."""
import math

import pandas as pd
import pytest
import shapely
from shapely.geometry import Point

from src.geography.divisions import (
    assign_divisions,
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


def test_known_cities_are_assigned_to_their_divisions(divisions):
    cities = pd.DataFrame(
        [
            {"city": "Santiago", "latitude": -33.4489, "longitude": -70.6693},
            {"city": "Manaus", "latitude": -3.1190, "longitude": -60.0217},
            {"city": "Ciudad de Mexico", "latitude": 19.4326, "longitude": -99.1332},
            {"city": "Cayenne", "latitude": 4.9224, "longitude": -52.3135},
            {"city": "San Juan", "latitude": 18.4655, "longitude": -66.1057},
        ]
    )
    result = assign_divisions(cities, divisions)
    assert result["city"].tolist() == [
        "Santiago",
        "Manaus",
        "Ciudad de Mexico",
        "Cayenne",
        "San Juan",
    ]
    assert result["country_code"].tolist() == ["CHL", "BRA", "MEX", "GUF", "PRI"]
    assert result["division_id"].tolist() == ["CL-RM", "BR-AM", "MX-DIF", "FR-GF", "US-PR"]


def test_points_outside_latam_are_dropped(divisions):
    points = pd.DataFrame(
        [
            {"label": "Atlantic", "latitude": 10.0, "longitude": -40.0},
            {"label": "Miami", "latitude": 25.7617, "longitude": -80.1918},
            {"label": "El Paso", "latitude": 31.7619, "longitude": -106.4850},
        ]
    )
    result = assign_divisions(points, divisions)
    assert result.empty
    assert {"country_code", "division_id"} <= set(result.columns)


def test_point_just_off_coast_is_kept_by_fallback(divisions):
    latitude, longitude = -33.932967, -71.871949
    point = Point(longitude, latitude)
    assert not shapely.intersects(divisions["geometry"].to_numpy(), point).any()
    result = assign_divisions(
        pd.DataFrame([{"latitude": latitude, "longitude": longitude}]), divisions
    )
    assert len(result) == 1
    assert result.iloc[0]["division_id"] == "CL-LI"
    assert result.iloc[0]["country_code"] == "CHL"


def test_foreign_land_near_border_is_not_pulled_in(divisions):
    latitude, longitude = 29.2838205, -103.8274930938814
    point = Point(longitude, latitude)
    distance = float(shapely.distance(divisions["geometry"].to_numpy(), point).min())
    assert 0 < distance < 0.01
    result = assign_divisions(
        pd.DataFrame([{"latitude": latitude, "longitude": longitude}]), divisions
    )
    assert result.empty


def test_point_on_shared_border_yields_exactly_one_row(divisions):
    latitude, longitude = -3.18611, -56.756659
    point = Point(longitude, latitude)
    by_id = divisions.set_index("division_id")
    assert by_id.loc["BR-AM", "geometry"].covers(point)
    assert by_id.loc["BR-PA", "geometry"].covers(point)
    result = assign_divisions(
        pd.DataFrame([{"latitude": latitude, "longitude": longitude}]), divisions
    )
    assert len(result) == 1
    assert result.iloc[0]["division_id"] in {"BR-AM", "BR-PA"}
    assert result.iloc[0]["country_code"] == "BRA"


def test_country_filter_restricts_assignment_and_fallback(divisions):
    points = pd.DataFrame(
        [
            {"city": "Santiago", "latitude": -33.4489, "longitude": -70.6693},
            {"city": "Manaus", "latitude": -3.1190, "longitude": -60.0217},
            {"city": "Buenos Aires", "latitude": -34.6037, "longitude": -58.3816},
        ]
    )
    chile_only = assign_divisions(points, divisions, countries=["CHL"])
    assert chile_only["city"].tolist() == ["Santiago"]
    assert chile_only["country_code"].tolist() == ["CHL"]
    assert chile_only["division_id"].tolist() == ["CL-RM"]

    both = assign_divisions(points, divisions, countries=["CHL", "BRA"])
    assert both["city"].tolist() == ["Santiago", "Manaus"]
    assert set(both["country_code"]) == {"CHL", "BRA"}

    near_border = pd.DataFrame(
        [{"latitude": -33.66411114226786, "longitude": -69.89298683101072}]
    )
    assert assign_divisions(near_border, divisions).iloc[0]["country_code"] == "ARG"
    assert assign_divisions(near_border, divisions, countries=["CHL"]).empty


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
