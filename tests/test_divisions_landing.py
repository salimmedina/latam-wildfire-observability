"""Pruebas de la escritura de divisiones y puntos climáticos en landing."""
import json
from pathlib import Path

import pytest
from shapely.geometry import Point, shape

from src.geography import landing
from src.geography.divisions import load_divisions


def _rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_write_divisions_writes_chile_with_geometry_and_points(tmp_path):
    path = landing.write_divisions(tmp_path, ["CHL"])

    assert path.parent == tmp_path / "divisions"
    assert path.name.startswith("divisions_") and path.name.endswith(".json")
    assert len(path.name) == len("divisions_") + 12 + len(".json")

    rows = _rows(path)
    assert len(rows) == 16
    assert [row["division_id"] for row in rows] == sorted(
        row["division_id"] for row in rows
    )
    assert sum(len(row["weather_points"]) for row in rows) == 19

    source = load_divisions()
    source = source[source["country_code"] == "CHL"].set_index("division_id")
    for row in rows:
        assert set(row) == {
            "division_id",
            "country_code",
            "country_name",
            "division_name",
            "area_km2",
            "geojson",
            "weather_points",
        }
        assert row["country_code"] == "CHL"
        assert row["country_name"] == "Chile"
        assert row["area_km2"] > 0
        assert isinstance(row["geojson"], str)
        geometry = shape(json.loads(row["geojson"]))
        assert geometry.is_valid and not geometry.is_empty
        assert geometry.equals(source.loc[row["division_id"], "geometry"])
        assert len(row["weather_points"]) >= 1
        for point in row["weather_points"]:
            assert set(point) == {"point_id", "latitude", "longitude"}
            assert geometry.contains(Point(point["longitude"], point["latitude"]))


def test_write_divisions_repeated_does_not_create_or_modify_files(tmp_path):
    first = landing.write_divisions(tmp_path, ["CHL"])
    content = first.read_bytes()
    modified = first.stat().st_mtime_ns

    second = landing.write_divisions(tmp_path, ["CHL"])

    assert second == first
    assert list((tmp_path / "divisions").iterdir()) == [first]
    assert first.read_bytes() == content
    assert first.stat().st_mtime_ns == modified


def test_write_divisions_with_different_content_creates_another_file(tmp_path, monkeypatch):
    first = landing.write_divisions(tmp_path, ["CHL"])
    first_content = first.read_bytes()
    original_loader = landing.load_divisions

    def changed_loader():
        divisions = original_loader()
        divisions.loc[divisions["country_code"] == "CHL", "area_km2"] += 1.0
        return divisions

    monkeypatch.setattr(landing, "load_divisions", changed_loader)
    second = landing.write_divisions(tmp_path, ["CHL"])

    assert second != first
    assert second.exists() and first.exists()
    assert first.read_bytes() == first_content
    assert second.read_bytes() != first_content


def test_write_divisions_after_interrupted_publish_leaves_complete_file(
    tmp_path, monkeypatch
):
    original_rename = Path.rename

    def fail_rename(self, target):
        raise OSError("interrupción simulada")

    monkeypatch.setattr(Path, "rename", fail_rename)
    with pytest.raises(OSError):
        landing.write_divisions(tmp_path, ["CHL"])

    monkeypatch.setattr(Path, "rename", original_rename)
    path = landing.write_divisions(tmp_path, ["CHL"])

    assert len(_rows(path)) == 16
    assert list((tmp_path / "divisions").iterdir()) == [path]


def test_write_divisions_rejects_countries_without_divisions(tmp_path):
    with pytest.raises(ValueError) as error:
        landing.write_divisions(tmp_path, ["XXX", "YYY"])

    assert "XXX" in str(error.value) and "YYY" in str(error.value)
    assert list(tmp_path.iterdir()) == []
