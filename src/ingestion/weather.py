"""Descarga de clima diario de Open-Meteo a landing y registro de cada extracción."""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import time

from src.ingestion.extractions import loaded_days, save_extraction
from src.ingestion.open_meteo_api import fetch_weather
from src.ingestion.pending_days import contiguous_ranges
from src.utils.common import date_chunks

SOURCE = "open_meteo"
PRODUCT = "era5"
MAX_DAYS = 92
# Open-Meteo permite 600 llamadas por minuto. Cada punto de un tramo de 92 días
# cuesta 92/14, unas 6,6 llamadas; los 19 puntos suman unas 125: 15 segundos sobran.
REQUEST_INTERVAL_SECONDS = 15


def sleep(seconds: float) -> None:
    """Espera entre peticiones; los tests reemplazan esta función."""
    time.sleep(seconds)


def download_weather(
    points: list[dict],
    start: date,
    end: date,
    reload_days: int,
    landing: str | Path,
) -> list[Path]:
    """Descarga los días pendientes en tramos y devuelve los registros escritos."""
    if not points:
        return []
    landing = Path(landing)
    yesterday = datetime.now(timezone.utc).date() - timedelta(days=1)
    end = min(end, yesterday)
    if start > end:
        return []
    loaded = loaded_days(landing, SOURCE, reload_days)
    pending = []
    day = start
    while day <= end:
        if (day, PRODUCT) not in loaded:
            pending.append(day)
        day += timedelta(days=1)
    records: list[Path] = []
    first = True
    for range_start, range_end in contiguous_ranges(pending):
        for chunk_start, chunk_end in date_chunks(range_start, range_end, MAX_DAYS):
            if not first:
                sleep(REQUEST_INTERVAL_SECONDS)
            first = False
            rows = fetch_weather(points, chunk_start, chunk_end)
            records.append(
                save_extraction(
                    landing,
                    "weather",
                    SOURCE,
                    PRODUCT,
                    chunk_start,
                    chunk_end,
                    rows,
                )
            )
    return records
