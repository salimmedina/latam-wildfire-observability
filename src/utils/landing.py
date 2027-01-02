"""Escritura de archivos JSON en landing, sin sobrescribir nunca."""
import json
from collections.abc import Iterable
from pathlib import Path


def write_json_lines(path: str | Path, rows: Iterable[dict]) -> Path:
    """Escribe una línea JSON por fila. Falla si el archivo ya existe."""
    path = Path(path)
    text = "".join(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n" for row in rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "x", encoding="utf-8") as handle:
        handle.write(text)
    return path
