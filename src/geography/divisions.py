"""Divisiones administrativas de LATAM y puntos climáticos."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import shapely
from shapely.geometry import Point, Polygon, shape
from shapely.geometry.base import BaseGeometry

from src.utils.common import ROOT

DEFAULT_DIVISIONS_PATH = ROOT / "data" / "latam_divisions.geojson"
WEATHER_POINT_AREA_KM2 = 100_000.0
EARTH_RADIUS_KM = 6371.0088

_DIVISION_COLUMNS = [
    "division_id",
    "country_code",
    "country_name",
    "division_name",
    "area_km2",
    "geometry",
]
_WINDOW_COLUMNS = ["point_id", "division_id", "latitude", "longitude"]


def _ring_area_km2(coords) -> float:
    """Área esférica de un anillo cerrado en grados (fórmula del exceso esférico)."""
    total = 0.0
    for (x1, y1), (x2, y2) in zip(coords[:-1], coords[1:]):
        total += math.radians(x2 - x1) * (
            2.0 + math.sin(math.radians(y1)) + math.sin(math.radians(y2))
        )
    return abs(total) * EARTH_RADIUS_KM ** 2 / 2.0


def spherical_area_km2(geometry: BaseGeometry) -> float:
    """Área esférica en km² de una geometría poligonal (radio medio terrestre)."""
    if geometry is None or geometry.is_empty:
        return 0.0
    geom_type = geometry.geom_type
    if geom_type == "Polygon":
        outer = _ring_area_km2(geometry.exterior.coords)
        holes = sum(_ring_area_km2(ring.coords) for ring in geometry.interiors)
        return outer - holes
    if geom_type in ("MultiPolygon", "GeometryCollection"):
        return sum(spherical_area_km2(part) for part in geometry.geoms)
    return 0.0


def _polygons(geometry: BaseGeometry) -> list[Polygon]:
    """Extrae los polígonos de una geometría poligonal."""
    if geometry.geom_type == "Polygon":
        return [geometry]
    if geometry.geom_type == "MultiPolygon":
        return list(geometry.geoms)
    raise ValueError(f"Geometría no poligonal: {geometry.geom_type}")


def load_divisions(path: str | Path = DEFAULT_DIVISIONS_PATH) -> pd.DataFrame:
    """Carga las divisiones de LATAM con sus atributos y geometrías de Shapely."""
    with open(path, encoding="utf-8") as handle:
        payload = json.load(handle)
    records = []
    for feature in payload.get("features", []):
        props = feature["properties"]
        records.append(
            {
                "division_id": str(props["division_id"]),
                "country_code": str(props["country_code"]),
                "country_name": str(props["country_name"]),
                "division_name": str(props["division_name"]),
                "area_km2": float(props["area_km2"]),
                "geometry": shape(feature["geometry"]),
            }
        )
    return pd.DataFrame.from_records(records, columns=_DIVISION_COLUMNS)


def _van_der_corput(indices: np.ndarray, base: int) -> np.ndarray:
    """Secuencia de Halton determinista para una base y un rango de índices."""
    result = np.zeros(indices.shape[0], dtype=float)
    current = indices.astype(np.int64)
    factor = 1.0 / base
    while np.any(current > 0):
        result += factor * (current % base)
        current //= base
        factor /= base
    return result


def _interior_candidates(polygon: Polygon, target: int) -> np.ndarray:
    """Puntos deterministas estrictamente interiores al polígono."""
    minx, miny, maxx, maxy = polygon.bounds
    found: list[np.ndarray] = []
    total = 0
    next_index = 1
    batch_size = 2048
    max_index = 200_000
    while total < target and next_index <= max_index:
        count = min(batch_size, max_index - next_index + 1)
        indices = np.arange(next_index, next_index + count, dtype=np.int64)
        next_index += count
        xs = minx + _van_der_corput(indices, 2) * (maxx - minx)
        ys = miny + _van_der_corput(indices, 3) * (maxy - miny)
        inside = shapely.contains_xy(polygon, xs, ys)
        if np.any(inside):
            batch = np.column_stack((xs[inside], ys[inside]))
            found.append(batch)
            total += len(batch)
    if not found:
        return np.empty((0, 2), dtype=float)
    return np.vstack(found)


def _spread_in_polygon(polygon: Polygon, count: int) -> list[Point]:
    """Genera ``count`` puntos repartidos por el polígono, de forma determinista."""
    if count == 1:
        return [polygon.representative_point()]
    target = max(count * 30, 300)
    candidates = _interior_candidates(polygon, target)
    if len(candidates) < count - 1:
        raise ValueError("No se encontraron suficientes puntos interiores para la división")
    center_lat = math.radians((polygon.bounds[1] + polygon.bounds[3]) / 2.0)
    scale_x = max(math.cos(center_lat), 1e-6)
    scaled = np.column_stack((candidates[:, 0] * scale_x, candidates[:, 1]))
    anchor = polygon.representative_point()
    anchor_scaled = np.array([anchor.x * scale_x, anchor.y])
    min_d2 = np.sum((scaled - anchor_scaled) ** 2, axis=1)
    selected = [anchor]
    for _ in range(count - 1):
        index = int(np.argmax(min_d2))
        x, y = candidates[index]
        selected.append(Point(float(x), float(y)))
        d2 = np.sum((scaled - scaled[index]) ** 2, axis=1)
        np.minimum(min_d2, d2, out=min_d2)
        min_d2[index] = -1.0
    return selected


def _allocate_counts(count: int, weights: list[float]) -> list[int]:
    """Reparte ``count`` puntos entre polígonos proporcionalmente a su área."""
    total = sum(weights)
    if total <= 0:
        weights = [1.0] * len(weights)
        total = float(len(weights))
    exact = [count * weight / total for weight in weights]
    allocation = [int(math.floor(value)) for value in exact]
    remaining = count - sum(allocation)
    order = sorted(
        range(len(weights)),
        key=lambda i: (-(exact[i] - allocation[i]), -weights[i], i),
    )
    for index in order[:remaining]:
        allocation[index] += 1
    return allocation


def _spread_points(geometry: BaseGeometry, count: int) -> list[Point]:
    """Reparte ``count`` puntos por todos los componentes de una división."""
    polygons = _polygons(geometry)
    weights = [spherical_area_km2(polygon) for polygon in polygons]
    allocation = _allocate_counts(count, weights)
    points: list[Point] = []
    for polygon, amount in zip(polygons, allocation):
        if amount:
            points.extend(_spread_in_polygon(polygon, amount))
    return points


def weather_points(divisions: pd.DataFrame) -> pd.DataFrame:
    """Puntos climáticos fijos: uno por división más uno por cada 100.000 km²."""
    rows = []
    ordered = divisions.sort_values("division_id", kind="stable")
    for division_id, area_km2, geometry in ordered[
        ["division_id", "area_km2", "geometry"]
    ].itertuples(index=False):
        count = max(1, math.ceil(float(area_km2) / WEATHER_POINT_AREA_KM2))
        points = sorted(
            _spread_points(geometry, count), key=lambda point: (point.x, point.y)
        )
        for index, point in enumerate(points, start=1):
            rows.append(
                {
                    "point_id": f"{division_id}-{index:02d}",
                    "division_id": division_id,
                    "latitude": point.y,
                    "longitude": point.x,
                }
            )
    return pd.DataFrame(rows, columns=_WINDOW_COLUMNS)
