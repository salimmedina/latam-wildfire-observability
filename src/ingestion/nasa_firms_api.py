"""Cliente de NASA FIRMS para disponibilidad y detecciones VIIRS NOAA-20."""
from datetime import date, timedelta
import csv
import io

import pandas as pd

from src.utils import api_client
from src.utils.api_client import ApiError
from src.utils.common import date_chunks

BASE_URL = "https://firms.modaps.eosdis.nasa.gov/api"
ANNUAL_BASE_URL = "https://firms.modaps.eosdis.nasa.gov/data/country/viirs-jpss1"
PRODUCT_SP = "VIIRS_NOAA20_SP"
PRODUCT_NRT = "VIIRS_NOAA20_NRT"
MAX_DAYS = 5

SP_COLUMNS = [
    "latitude", "longitude", "bright_ti4", "scan", "track", "acq_date",
    "acq_time", "satellite", "instrument", "confidence", "version",
    "bright_ti5", "frp", "daynight", "type",
]
NRT_COLUMNS = SP_COLUMNS[:-1]
_PRODUCT_COLUMNS = {PRODUCT_SP: SP_COLUMNS, PRODUCT_NRT: NRT_COLUMNS}


def _parse_date(value: str) -> date:
    """Lee una fecha ISO de FIRMS, admitiendo una hora tras ella."""
    return date.fromisoformat(value.strip().replace("T", " ").split(" ")[0])


def fetch_availability(map_key: str) -> dict[str, tuple[date, date]]:
    """Devuelve el rango de fechas disponible por producto en FIRMS."""
    url = f"{BASE_URL}/data_availability/csv/{map_key}/ALL"
    response = api_client.get(url, label="FIRMS disponibilidad")
    text = response.text.lstrip("\ufeff")
    lines = text.splitlines()
    header = (
        [field.strip() for field in next(csv.reader([lines[0]]))] if lines else []
    )
    if header != ["data_id", "min_date", "max_date"]:
        raise ApiError("FIRMS disponibilidad: respuesta inesperada")
    availability: dict[str, tuple[date, date]] = {}
    try:
        for row in csv.DictReader(io.StringIO(text)):
            data_id = (row.get("data_id") or "").strip()
            min_date = (row.get("min_date") or "").strip()
            max_date = (row.get("max_date") or "").strip()
            if not data_id or not min_date or not max_date:
                continue
            availability[data_id] = (_parse_date(min_date), _parse_date(max_date))
    except (csv.Error, ValueError, TypeError):
        raise ApiError("FIRMS disponibilidad: respuesta inesperada") from None
    return availability


def _product_for_day(day: date, availability: dict[str, tuple[date, date]]) -> str | None:
    """Elige SP si cubre el día y, si no, NRT."""
    for product in (PRODUCT_SP, PRODUCT_NRT):
        interval = availability.get(product)
        if interval is not None and interval[0] <= day <= interval[1]:
            return product
    return None


def _append_run(
    plan: list[tuple[str, date, date]],
    product: str,
    start: date,
    end: date,
) -> None:
    """Agrega un tramo de un solo producto dividido en chunks de hasta 5 días."""
    for chunk_start, chunk_end in date_chunks(start, end, MAX_DAYS):
        plan.append((product, chunk_start, chunk_end))


def plan_requests(
    start: date,
    end: date,
    availability: dict[str, tuple[date, date]],
) -> list[tuple[str, date, date]]:
    """Planifica pedidos por producto, mes calendario y tramos de hasta 5 días."""
    plan: list[tuple[str, date, date]] = []
    run_product: str | None = None
    run_start = start
    day = start
    while day <= end:
        product = _product_for_day(day, availability)
        if product is None:
            raise ValueError(f"FIRMS no tiene cobertura para {day.isoformat()}")
        new_month = (day.year, day.month) != (run_start.year, run_start.month)
        if product != run_product or (run_product is not None and new_month):
            if run_product is not None:
                _append_run(plan, run_product, run_start, day - timedelta(days=1))
            run_product = product
            run_start = day
        day += timedelta(days=1)
    if run_product is not None:
        _append_run(plan, run_product, run_start, end)
    return plan


def _parse_detections(
    text: str, expected: list[str], message: str
) -> pd.DataFrame:
    """Valida encabezado y filas de un CSV de FIRMS y lo lee con valores como texto."""
    text = text.lstrip("\ufeff")
    try:
        reader = csv.reader(io.StringIO(text))
        header = [field.strip() for field in next(reader, [])]
        if header != expected:
            raise ApiError(message)
        for row in reader:
            if not row:
                continue
            if len(row) != len(expected):
                raise ApiError(message)
    except csv.Error:
        raise ApiError(message) from None
    try:
        return pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)
    except (csv.Error, ValueError):
        raise ApiError(message) from None


def fetch_detections(
    map_key: str,
    product: str,
    bbox: tuple[float, float, float, float] | list[float],
    start: date,
    end: date,
) -> pd.DataFrame:
    """Descarga las detecciones de un producto y rango de hasta 5 días."""
    if product not in _PRODUCT_COLUMNS:
        raise ValueError(f"Producto FIRMS no soportado: {product}")
    days = (end - start).days + 1
    if not 1 <= days <= MAX_DAYS:
        raise ValueError("El rango de fechas debe cubrir entre 1 y 5 días")
    west, south, east, north = bbox
    area = f"{west},{south},{east},{north}"
    url = f"{BASE_URL}/area/csv/{map_key}/{product}/{area}/{days}/{start.isoformat()}"
    response = api_client.get(url, label=f"FIRMS detecciones {product}")
    message = f"FIRMS detecciones ({product}): respuesta inesperada"
    df = _parse_detections(response.text, _PRODUCT_COLUMNS[product], message)
    if product == PRODUCT_NRT:
        df["type"] = None
    return df[SP_COLUMNS]


def fetch_annual_detections(country: str, year: int) -> pd.DataFrame | None:
    """Descarga el archivo anual SP de un país; devuelve ``None`` si aún no existe."""
    url = f"{ANNUAL_BASE_URL}/{year}/viirs-jpss1_{year}_{country}.csv"
    label = f"FIRMS archivo anual {year}"
    response = api_client.get(url, label=label, missing_ok=True)
    if response.status_code == 404:
        return None
    df = _parse_detections(response.text, SP_COLUMNS, f"{label}: respuesta inesperada")
    if df.empty:
        raise ApiError(f"{label}: sin detecciones")
    for value in df["acq_date"]:
        try:
            day = _parse_date(value)
        except ValueError:
            raise ApiError(f"{label}: fechas inválidas") from None
        if day.year != year:
            raise ApiError(f"{label}: fechas fuera del año {year}")
    return df[SP_COLUMNS]
