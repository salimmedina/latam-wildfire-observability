"""Escritura de divisiones y puntos climáticos de la referencia del repo en landing."""
import hashlib
import json
from pathlib import Path

from shapely.geometry import mapping

from src.geography.divisions import load_divisions, weather_points
from src.utils.landing import write_json_lines


def write_divisions(landing: str | Path, countries: list[str]) -> Path:
    """Escribe una línea por división de los países pedidos, con geometría y puntos."""
    requested = list(countries)
    divisions = load_divisions()
    divisions = divisions[divisions["country_code"].isin(requested)]
    if divisions.empty:
        raise ValueError(f"No hay divisiones para los países pedidos: {requested}")
    divisions = divisions.sort_values("division_id", kind="stable")
    points = weather_points(divisions)
    points_by_division: dict[str, list[dict]] = {}
    for point in points.to_dict("records"):
        points_by_division.setdefault(point["division_id"], []).append(
            {
                "point_id": point["point_id"],
                "latitude": float(point["latitude"]),
                "longitude": float(point["longitude"]),
            }
        )
    rows = []
    for division in divisions.to_dict("records"):
        rows.append(
            {
                "division_id": division["division_id"],
                "country_code": division["country_code"],
                "country_name": division["country_name"],
                "division_name": division["division_name"],
                "area_km2": float(division["area_km2"]),
                "geojson": json.dumps(
                    mapping(division["geometry"]),
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
                "weather_points": points_by_division.get(division["division_id"], []),
            }
        )
    # El hash usa la misma serialización que write_json_lines para el nombre del archivo.
    content = "".join(
        json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n" for row in rows
    )
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:12]
    path = Path(landing) / "divisions" / f"divisions_{digest}.json"
    if path.exists():
        return path
    return write_json_lines(path, rows)
