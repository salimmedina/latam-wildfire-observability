"""Configuración, fechas y ejecución de DDL compartidas por todas las capas."""
import re
from datetime import date, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def load_config() -> dict:
    """Lee config/pipeline.yml y devuelve las fechas como ``date``."""
    return yaml.safe_load((ROOT / "config" / "pipeline.yml").read_text())


def date_chunks(start: date, end: date, size: int) -> list[tuple[date, date]]:
    """Divide [start, end], ambos incluidos, en tramos de hasta ``size`` días."""
    if size < 1:
        raise ValueError("size debe ser al menos 1")
    chunks = []
    while start <= end:
        stop = min(start + timedelta(days=size - 1), end)
        chunks.append((start, stop))
        start = stop + timedelta(days=1)
    return chunks


def sql_statements(path: str, **values: str) -> list[str]:
    """Sentencias de un archivo SQL del repo, con cada ``${nombre}`` ya sustituido."""
    text = (ROOT / path).read_text()
    for name, value in values.items():
        text = text.replace("${" + name + "}", value)
    # Solo separa en los ";" de fin de línea: los comentarios pueden contener otros.
    return [s.strip() for s in re.split(r";\s*$", text, flags=re.M) if s.strip()]


def ddl_statements(catalog: str) -> list[str]:
    """Sentencias de sql/ddl en orden, con el catálogo ya sustituido."""
    paths = sorted((ROOT / "sql" / "ddl").glob("*.sql"))
    return [s for path in paths for s in sql_statements(str(path.relative_to(ROOT)), catalog=catalog)]
