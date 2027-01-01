"""Script de una sola vez: construye data/latam_divisions.geojson desde Natural Earth 10m admin-1."""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

import shapely
from shapely.geometry import mapping, shape
from shapely.validation import make_valid

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.geography.divisions import spherical_area_km2  # noqa: E402

SCOPE_COUNTRIES = (
    "MEX", "GTM", "BLZ", "SLV", "HND", "NIC", "CRI", "PAN", "COL", "VEN",
    "GUY", "SUR", "GUF", "ECU", "PER", "BOL", "BRA", "PRY", "URY", "ARG",
    "CHL", "CUB", "HTI", "DOM", "JAM", "PRI", "TTO", "BHS", "BRB", "LCA",
    "VCT", "GRD", "ATG", "DMA", "KNA", "GLP", "MTQ", "ABW", "CUW",
)
EXPECTED_DIVISIONS = 563
COUNTRY_NAMES_ES = {
    "MEX": "México",
    "GTM": "Guatemala",
    "BLZ": "Belice",
    "SLV": "El Salvador",
    "HND": "Honduras",
    "NIC": "Nicaragua",
    "CRI": "Costa Rica",
    "PAN": "Panamá",
    "COL": "Colombia",
    "VEN": "Venezuela",
    "GUY": "Guyana",
    "SUR": "Surinam",
    "GUF": "Guayana Francesa",
    "ECU": "Ecuador",
    "PER": "Perú",
    "BOL": "Bolivia",
    "BRA": "Brasil",
    "PRY": "Paraguay",
    "URY": "Uruguay",
    "ARG": "Argentina",
    "CHL": "Chile",
    "CUB": "Cuba",
    "HTI": "Haití",
    "DOM": "República Dominicana",
    "JAM": "Jamaica",
    "PRI": "Puerto Rico",
    "TTO": "Trinidad y Tobago",
    "BHS": "Bahamas",
    "BRB": "Barbados",
    "LCA": "Santa Lucía",
    "VCT": "San Vicente y las Granadinas",
    "GRD": "Granada",
    "ATG": "Antigua y Barbuda",
    "DMA": "Dominica",
    "KNA": "San Cristóbal y Nieves",
    "GLP": "Guadalupe",
    "MTQ": "Martinica",
    "ABW": "Aruba",
    "CUW": "Curazao",
}
MISSING_DIVISION_NAMES_ES = {
    "CO-X01~": "Isla menor de Colombia",
    "VE-X01~": "Isla menor de Venezuela",
    "MX-X01~": "Isla menor de México",
}
VALID_ISO_3166_2 = re.compile(r"^[A-Z]{2}-[A-Z0-9]{1,3}$")
SIMPLIFY_TOLERANCE_DEG = 0.0005
COORDINATE_DECIMALS = 6
MASK_BUFFER_DEG = 0.011
MAX_FILE_BYTES = 5_000_000
SCOPE_SET = set(SCOPE_COUNTRIES)


def _scope_country_code(props: dict) -> str | None:
    """Código ISO alpha-3 del país si la división pertenece a LATAM."""
    adm0 = props.get("adm0_a3")
    if adm0 in SCOPE_SET:
        return adm0
    # GUF, GLP y MTQ vienen bajo Francia; su código está en gu_a3 (iso_a2 es FR).
    if adm0 == "FRA":
        gu_a3 = props.get("gu_a3")
        if gu_a3 in SCOPE_SET:
            return gu_a3
    return None


def _polygonal(geometry):
    """Deja solo la parte poligonal de una geometría validándola."""
    if geometry is None or geometry.is_empty:
        return None
    if not geometry.is_valid:
        geometry = make_valid(geometry)
    if geometry.geom_type == "GeometryCollection":
        parts = [
            part
            for part in geometry.geoms
            if part.geom_type in ("Polygon", "MultiPolygon") and not part.is_empty
        ]
        geometry = shapely.union_all(parts) if parts else None
    if geometry is None or geometry.is_empty:
        return None
    if geometry.geom_type not in ("Polygon", "MultiPolygon"):
        return None
    if not geometry.is_valid:
        geometry = make_valid(geometry)
    return geometry if geometry.geom_type in ("Polygon", "MultiPolygon") else None


def _assign_division_ids(records: list[dict]) -> None:
    """Usa iso_3166_2 si es válido y único; si no, adm1_code normalizado."""
    iso_counts = Counter(record["iso_3166_2"] for record in records)
    used: set[str] = set()
    for record in records:
        iso = record["iso_3166_2"]
        if iso and VALID_ISO_3166_2.match(iso) and iso_counts[iso] == 1:
            record["division_id"] = iso
            used.add(iso)
        else:
            record["division_id"] = None
    for record in records:
        if record["division_id"] is not None:
            continue
        adm1_code = re.sub(r"[^A-Za-z0-9]+", "-", str(record["adm1_code"])).strip("-").upper()
        if not adm1_code:
            raise ValueError(f"División sin identificador: {record['name_es']!r}")
        if adm1_code in used:
            raise ValueError(f"Identificador de respaldo duplicado: {adm1_code}")
        record["division_id"] = adm1_code
        used.add(adm1_code)


def _out_of_scope_land(features: list[dict], scope_geometries: list) -> object | None:
    """Tierra fuera de LATAM a menos de 0.011° de alguna división del alcance."""
    latam_union = shapely.union_all(scope_geometries)
    buffer_geom = latam_union.buffer(MASK_BUFFER_DEG)
    minx, miny, maxx, maxy = buffer_geom.bounds
    parts = []
    for feature in features:
        props = feature.get("properties") or {}
        if _scope_country_code(props) is not None:
            continue
        raw = feature.get("geometry")
        if not raw:
            continue
        geometry = shape(raw)
        if geometry.is_empty:
            continue
        gminx, gminy, gmaxx, gmaxy = geometry.bounds
        if gmaxx < minx or gminx > maxx or gmaxy < miny or gminy > maxy:
            continue
        if not geometry.is_valid:
            geometry = make_valid(geometry)
        if not buffer_geom.intersects(geometry):
            continue
        clipped = _polygonal(geometry.intersection(buffer_geom))
        if clipped is not None:
            parts.append(clipped)
    if not parts:
        return None
    mask = shapely.union_all(parts)
    mask = shapely.transform(mask, lambda coords: coords.round(COORDINATE_DECIMALS))
    if not mask.is_valid:
        raise ValueError("La máscara de tierra fuera de alcance no es válida")
    return mask


def build(input_path: str | Path, output_path: str | Path) -> dict:
    """Genera el GeoJSON de divisiones y devuelve las métricas de la construcción."""
    input_path = Path(input_path)
    output_path = Path(output_path)
    with input_path.open(encoding="utf-8") as handle:
        payload = json.load(handle)
    features = payload.get("features")
    if not isinstance(features, list):
        raise ValueError("El GeoJSON de entrada no tiene una lista de features")

    records = []
    geometries = []
    for order, feature in enumerate(features):
        props = feature.get("properties") or {}
        country_code = _scope_country_code(props)
        if country_code is None:
            continue
        if country_code not in COUNTRY_NAMES_ES:
            raise ValueError(f"País sin nombre en español: {country_code}")
        geometry = _polygonal(shape(feature["geometry"]))
        if geometry is None:
            raise ValueError(f"Geometría inválida para {props.get('iso_3166_2')}")
        iso = props.get("iso_3166_2")
        name_es = (props.get("name_es") or "").strip()
        if not name_es:
            name_es = MISSING_DIVISION_NAMES_ES.get(iso, "").strip()
        if not name_es:
            raise ValueError(f"División sin nombre en español: {iso}")
        records.append(
            {
                "order": order,
                "adm1_code": props.get("adm1_code"),
                "iso_3166_2": iso,
                "country_code": country_code,
                "country_name": COUNTRY_NAMES_ES[country_code],
                "division_name": name_es,
                "geometry": geometry,
                "area_km2": spherical_area_km2(geometry),
            }
        )
        geometries.append(geometry)

    if len(records) != EXPECTED_DIVISIONS:
        raise ValueError(
            f"Se esperaban {EXPECTED_DIVISIONS} divisiones y se encontraron {len(records)}"
        )
    missing_countries = SCOPE_SET - {record["country_code"] for record in records}
    if missing_countries:
        raise ValueError(f"Faltan países del alcance: {sorted(missing_countries)}")

    _assign_division_ids(records)
    if len({record["division_id"] for record in records}) != len(records):
        raise ValueError("Los division_id no son únicos")
    for record in records:
        if not (record["area_km2"] > 0):
            raise ValueError(f"Área no positiva para {record['division_id']}")
        if not record["division_name"]:
            raise ValueError(f"Nombre vacío para {record['division_id']}")

    if not shapely.coverage_is_valid(geometries):
        raise ValueError("Las geometrías originales no forman una cobertura válida")
    simplified = [
        shapely.transform(geometry, lambda coords: coords.round(COORDINATE_DECIMALS))
        for geometry in shapely.coverage_simplify(geometries, SIMPLIFY_TOLERANCE_DEG)
    ]
    if not all(geometry.is_valid and not geometry.is_empty for geometry in simplified):
        raise ValueError("La simplificación produjo geometrías inválidas")
    if not shapely.coverage_is_valid(simplified):
        raise ValueError("La simplificación rompió la cobertura")

    out_features = []
    for record, geometry in zip(records, simplified):
        out_features.append(
            {
                "type": "Feature",
                "properties": {
                    "division_id": record["division_id"],
                    "country_code": record["country_code"],
                    "country_name": record["country_name"],
                    "division_name": record["division_name"],
                    "area_km2": round(record["area_km2"], 4),
                },
                "geometry": mapping(geometry),
            }
        )

    mask = _out_of_scope_land(features, geometries)
    out_payload = {"type": "FeatureCollection", "features": out_features}
    if mask is not None:
        out_payload["out_of_scope_land"] = mapping(mask)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(out_payload, ensure_ascii=False, separators=(",", ":"))
    output_path.write_text(text, encoding="utf-8")
    size_bytes = output_path.stat().st_size
    if size_bytes > MAX_FILE_BYTES:
        raise ValueError(f"El archivo pesa {size_bytes / 1e6:.2f} MB, más de 5 MB")

    original_union = shapely.union_all(geometries)
    simplified_union = shapely.union_all(simplified)
    gap_km2 = spherical_area_km2(original_union.difference(simplified_union))
    extra_km2 = spherical_area_km2(simplified_union.difference(original_union))
    internal_overlap_km2 = sum(
        spherical_area_km2(geometry) for geometry in simplified
    ) - spherical_area_km2(simplified_union)
    max_deviation_deg = max(
        original.hausdorff_distance(simple)
        for original, simple in zip(geometries, simplified)
    )
    metrics = {
        "divisions": len(out_features),
        "countries": len({record["country_code"] for record in records}),
        "size_bytes": size_bytes,
        "size_mb": size_bytes / 1_000_000,
        "gap_km2": gap_km2,
        "overlap_km2": extra_km2,
        "internal_overlap_km2": internal_overlap_km2,
        "max_deviation_deg": max_deviation_deg,
        "max_deviation_km": max_deviation_deg * 111.32,
        "fallback_ids": [
            record["division_id"]
            for record in records
            if not (
                record["iso_3166_2"]
                and VALID_ISO_3166_2.match(record["iso_3166_2"])
                and record["division_id"] == record["iso_3166_2"]
            )
        ],
    }
    print(f"Divisiones: {metrics['divisions']} ({metrics['countries']} países)")
    print(f"Tamaño final: {metrics['size_mb']:.2f} MB ({size_bytes} bytes)")
    print(
        "Gap vs original: "
        f"{metrics['gap_km2']:.3f} km²; overlap vs original: {metrics['overlap_km2']:.3f} km²; "
        f"solape interno: {metrics['internal_overlap_km2']:.6f} km²"
    )
    print(
        f"Desviación máxima (Hausdorff): {metrics['max_deviation_km']:.3f} km "
        f"({metrics['max_deviation_deg']:.6f}°)"
    )
    print(f"IDs de respaldo: {', '.join(metrics['fallback_ids'])}")
    return metrics


def main(argv: list[str] | None = None) -> None:
    """Entrada: ruta del GeoJSON de Natural Earth y ruta de salida."""
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 2:
        raise SystemExit(f"Uso: {Path(sys.argv[0]).name} <entrada.geojson> <salida.geojson>")
    build(arguments[0], arguments[1])


if __name__ == "__main__":
    main()
