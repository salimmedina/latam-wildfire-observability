"""Descarga de detecciones FIRMS a landing y registro de cada extracción."""
from datetime import date
from pathlib import Path

from src.ingestion.extractions import loaded_days, save_extraction
from src.ingestion.nasa_firms_api import (
    PRODUCT_NRT,
    PRODUCT_SP,
    fetch_availability,
    fetch_detections,
    plan_requests,
)
from src.ingestion.pending_days import contiguous_ranges, pending_days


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
    # Un día cuenta solo si ya había terminado al descargarlo.
    loaded = loaded_days(landing, "firms", 1)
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
        rows = [
            {
                column: None if value is None else str(value)
                for column, value in row.items()
            }
            for row in detections.to_dict("records")
        ]
        records.append(
            save_extraction(
                landing,
                "detections",
                "firms",
                product,
                request_start,
                request_end,
                rows,
            )
        )
    return records
