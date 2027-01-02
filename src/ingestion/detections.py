"""Descarga de detecciones FIRMS a landing y registro de cada extracción."""
from datetime import date, timedelta
from pathlib import Path

from src.ingestion.extractions import loaded_days, save_extraction
from src.ingestion.nasa_firms_api import (
    PRODUCT_NRT,
    PRODUCT_SP,
    fetch_annual_detections,
    fetch_availability,
    fetch_detections,
    plan_requests,
)
from src.ingestion.pending_days import contiguous_ranges, pending_days


def _rows(detections) -> list[dict]:
    return [
        {
            column: None if value is None else str(value)
            for column, value in row.items()
        }
        for row in detections.to_dict("records")
    ]


def _group_requests(
    planned: list[tuple[str, date, date]],
) -> list[tuple[str, date, date, list[tuple[date, date]]]]:
    """Agrupa peticiones contiguas del mismo producto y mes calendario."""
    groups: list[tuple[str, date, date, list[tuple[date, date]]]] = []
    for product, start, end in planned:
        if (
            groups
            and groups[-1][0] == product
            and (groups[-1][1].year, groups[-1][1].month) == (start.year, start.month)
            and start == groups[-1][2] + timedelta(days=1)
        ):
            _, group_start, _, chunks = groups[-1]
            groups[-1] = (product, group_start, end, [*chunks, (start, end)])
        else:
            groups.append((product, start, end, [(start, end)]))
    return groups


def download_detections(
    map_key: str,
    bbox: tuple[float, float, float, float] | list[float],
    country: str,
    start: date,
    end: date,
    reload_days: int,
    landing: str | Path,
) -> list[Path]:
    """Descarga los días pendientes y devuelve los registros escritos."""
    landing = Path(landing)
    availability = fetch_availability(map_key)
    sp_range = availability.get(PRODUCT_SP, (date.max, date.min))
    # Un día cuenta solo si ya había terminado al descargarlo.
    loaded = loaded_days(landing, "firms", 1)
    records: list[Path] = []
    for year in range(start.year, end.year + 1):
        year_start = date(year, 1, 1)
        year_end = date(year, 12, 31)
        if start > year_start or year_end > end:
            continue
        if sp_range[0] > year_start or sp_range[1] < year_end:
            continue
        if any(day.year == year for day, _ in loaded):
            continue
        detections = fetch_annual_detections(country, year)
        if detections is None:
            continue
        records.append(
            save_extraction(
                landing,
                "detections",
                "firms",
                PRODUCT_SP,
                year_start,
                year_end,
                _rows(detections),
            )
        )
        day = year_start
        while day <= year_end:
            loaded.add((day, PRODUCT_SP))
            day += timedelta(days=1)
    nrt_range = availability.get(PRODUCT_NRT)
    if nrt_range is not None:
        end = min(end, nrt_range[1])
    if start > end:
        return records
    pending = pending_days(start, end, loaded, sp_range, reload_days)
    planned = [
        request
        for range_start, range_end in contiguous_ranges(pending)
        for request in plan_requests(range_start, range_end, availability)
    ]
    for product, run_start, run_end, chunks in _group_requests(planned):
        rows: list[dict] = []
        for chunk_start, chunk_end in chunks:
            detections = fetch_detections(
                map_key, product, bbox, chunk_start, chunk_end
            )
            rows.extend(_rows(detections))
        records.append(
            save_extraction(
                landing,
                "detections",
                "firms",
                product,
                run_start,
                run_end,
                rows,
            )
        )
    return records
