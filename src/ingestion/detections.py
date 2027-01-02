"""Descarga de detecciones FIRMS a landing y registro de cada extracción."""
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from src.ingestion.nasa_firms_api import (
    PRODUCT_NRT,
    PRODUCT_SP,
    fetch_availability,
    fetch_detections,
    plan_requests,
)
from src.ingestion.pending_days import contiguous_ranges, pending_days
from src.utils.landing import write_json_lines


def loaded_days(landing: str | Path) -> set[tuple[date, str]]:
    """Días completos y productos con registro de FIRMS en ``<landing>/extractions``."""
    extractions = Path(landing) / "extractions"
    if not extractions.is_dir():
        return set()
    loaded: set[tuple[date, str]] = set()
    for path in sorted(extractions.glob("*.json")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            if record.get("source") != "firms":
                continue
            product = record["product"]
            extracted_at = datetime.fromisoformat(record["extracted_at"])
            if extracted_at.tzinfo is None:
                extracted_at = extracted_at.replace(tzinfo=timezone.utc)
            extracted_date = extracted_at.astimezone(timezone.utc).date()
            day = date.fromisoformat(record["start_date"])
            end = min(
                date.fromisoformat(record["end_date"]),
                extracted_date - timedelta(days=1),
            )
            while day <= end:
                loaded.add((day, product))
                day += timedelta(days=1)
    return loaded


def download_detections(
    map_key: str,
    bbox: tuple[float, float, float, float] | list[float],
    start: date,
    end: date,
    reload_days: int,
    landing: str | Path,
) -> list[Path]:
    """Descarga los días pendientes y devuelve los registros escritos."""
    landing = Path(landing)
    availability = fetch_availability(map_key)
    nrt_range = availability.get(PRODUCT_NRT)
    if nrt_range is not None:
        end = min(end, nrt_range[1])
    if start > end:
        return []
    sp_range = availability.get(PRODUCT_SP, (date.max, date.min))
    loaded = loaded_days(landing)
    pending = pending_days(start, end, loaded, sp_range, reload_days)
    planned = [
        request
        for range_start, range_end in contiguous_ranges(pending)
        for request in plan_requests(range_start, range_end, availability)
    ]
    records: list[Path] = []
    for product, request_start, request_end in planned:
        detections = fetch_detections(
            map_key, product, bbox, request_start, request_end
        )
        moment = datetime.now(timezone.utc)
        moment_text = moment.strftime("%Y%m%dT%H%M%S%fZ")
        name = (
            f"{product}_{request_start.isoformat()}_{request_end.isoformat()}_"
            f"{moment_text}.json"
        )
        file_path = None
        if not detections.empty:
            rows = [
                {
                    column: None if value is None else str(value)
                    for column, value in row.items()
                }
                for row in detections.to_dict("records")
            ]
            file_path = write_json_lines(landing / "detections" / name, rows)
        record = {
            "source": "firms",
            "product": product,
            "start_date": request_start.isoformat(),
            "end_date": request_end.isoformat(),
            "row_count": len(detections),
            "file": str(file_path) if file_path is not None else None,
            "extracted_at": moment.isoformat(),
        }
        records.append(
            write_json_lines(landing / "extractions" / name, [record])
        )
    return records
