"""Escritura de archivos JSON en landing, completos y sin sobrescribir nunca."""
import json
from collections.abc import Iterable
from pathlib import Path


def write_json_lines(path: str | Path, rows: Iterable[dict]) -> Path:
    """Escribe una línea JSON por fila. Falla si el archivo ya existe."""
    path = Path(path)
    if path.exists():
        raise FileExistsError(path)
    text = "".join(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n" for row in rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Si se interrumpe, queda solo el temporal: COPY INTO ignora los nombres que empiezan con "_".
    partial = path.with_name(f"_{path.name}.tmp")
    partial.write_text(text, encoding="utf-8")
    partial.rename(path)
    return path
