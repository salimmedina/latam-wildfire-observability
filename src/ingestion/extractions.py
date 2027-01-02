"""Registro compartido de extracciones en landing."""
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from src.utils.landing import write_json_lines


def loaded_days(
    landing: str | Path, source: str, min_age_days: int
) -> set[tuple[date, str]]:
    """Días y productos de ``source`` registrados con al menos ``min_age_days`` días.

    Un día cuenta solo si al extraerlo ya tenía esa antigüedad. Así los días
    recientes se vuelven a pedir hasta que la fuente los completa.
    """
    extractions = Path(landing) / "extractions"
    if not extractions.is_dir():
        return set()
    loaded: set[tuple[date, str]] = set()
    for path in sorted(extractions.rglob("*.json")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            if record.get("source") != source:
                continue
            product = record["product"]
            extracted_at = datetime.fromisoformat(record["extracted_at"])
            if extracted_at.tzinfo is None:
                extracted_at = extracted_at.replace(tzinfo=timezone.utc)
            extracted_date = extracted_at.astimezone(timezone.utc).date()
            day = date.fromisoformat(record["start_date"])
            end = min(
                date.fromisoformat(record["end_date"]),
                extracted_date - timedelta(days=min_age_days),
            )
            while day <= end:
                loaded.add((day, product))
                day += timedelta(days=1)
    return loaded


def save_extraction(
    landing: str | Path,
    table: str,
    source: str,
    product: str,
    start: date,
    end: date,
    rows: list[dict],
) -> Path:
    """Escribe los datos en ``<landing>/<table>/<AAAA>/<MM>`` y después el registro de la extracción."""
    landing = Path(landing)
    moment = datetime.now(timezone.utc)
    moment_text = moment.strftime("%Y%m%dT%H%M%S%fZ")
    name = f"{product}_{start.isoformat()}_{end.isoformat()}_{moment_text}.json"
    folder = Path(f"{start.year:04d}") / f"{start.month:02d}"
    file_path = None
    if rows:
        file_path = write_json_lines(landing / table / folder / name, rows)
    record = {
        "source": source,
        "product": product,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "row_count": len(rows),
        "file": str(file_path) if file_path is not None else None,
        "extracted_at": moment.isoformat(),
    }
    return write_json_lines(landing / "extractions" / folder / name, [record])
