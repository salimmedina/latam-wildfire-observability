"""Cliente de Open-Meteo Archive (ERA5): planificación, descarga y límite de cuota."""
import json
from collections import defaultdict, deque
from datetime import date, datetime, timedelta
from time import monotonic, sleep as time_sleep
from typing import Callable
from urllib.parse import urlencode

import pandas as pd

from src.utils import api_client
from src.utils.common import date_chunks

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
DAILY_VARIABLES = (
    "temperature_2m_max",
    "precipitation_sum",
    "wind_speed_10m_max",
    "wind_gusts_10m_max",
    "et0_fao_evapotranspiration",
)
HOURLY_VARIABLES = ("relative_humidity_2m", "vapour_pressure_deficit")
TOTAL_VARIABLES = len(DAILY_VARIABLES) + len(HOURLY_VARIABLES)
POINT_COLUMNS = ["point_id", "division_id", "latitude", "longitude"]
BRONZE_COLUMNS = ["point_id", "start_date", "end_date", "payload"]
PER_MINUTE_LIMIT = 500.0
PER_HOUR_LIMIT = 4500.0


def _as_date(value: date | datetime | str) -> date:
    """Convierte fechas o marcas de tiempo a ``date``."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value[:10])
    return pd.Timestamp(value).date()


def call_weight(locations: int, days: int, variables: int = TOTAL_VARIABLES) -> float:
    """Peso de una llamada: cada ubicación paga según días y variables pedidas."""
    if locations <= 0:
        return 0.0
    per_location = max(1.0, days / 14) * max(1.0, variables / 10)
    return float(locations * per_location)


class RateLimiter:
    """Ventana deslizante de peso por minuto y por hora, con reloj y espera inyectables."""

    def __init__(
        self,
        clock: Callable[[], float] = monotonic,
        sleep: Callable[[float], None] = time_sleep,
    ) -> None:
        self._clock = clock
        self._sleep = sleep
        self._events: deque[tuple[float, float]] = deque()

    def acquire(self, weight: float) -> None:
        """Espera hasta que quepa ``weight`` y lo registra en la ventana."""
        if weight <= 0:
            return
        if weight > PER_MINUTE_LIMIT or weight > PER_HOUR_LIMIT:
            raise ValueError("el peso de una llamada supera el límite de la ventana")
        while True:
            now = self._clock()
            while self._events and now - self._events[0][0] >= 3600:
                self._events.popleft()
            minute_used = sum(w for t, w in self._events if now - t < 60)
            hour_used = sum(w for _, w in self._events)
            if (
                minute_used + weight <= PER_MINUTE_LIMIT
                and hour_used + weight <= PER_HOUR_LIMIT
            ):
                break
            waits = []
            if minute_used + weight > PER_MINUTE_LIMIT:
                need = minute_used + weight - PER_MINUTE_LIMIT
                freed = 0.0
                for t, w in self._events:
                    if now - t >= 60:
                        continue
                    freed += w
                    if freed + 1e-9 >= need:
                        waits.append(t + 60 - now)
                        break
            if hour_used + weight > PER_HOUR_LIMIT:
                need = hour_used + weight - PER_HOUR_LIMIT
                freed = 0.0
                for t, w in self._events:
                    freed += w
                    if freed + 1e-9 >= need:
                        waits.append(t + 3600 - now)
                        break
            self._sleep(max(0.0, max(waits)))
        self._events.append((self._clock(), weight))


_DEFAULT_LIMITER = RateLimiter()


def pending_ranges(
    points: pd.DataFrame,
    start: date,
    end: date,
    loaded: set[tuple[str, date]],
) -> list[dict]:
    """Agrupa por tramo continuo faltante los puntos que comparten las mismas fechas."""
    start = _as_date(start)
    end = _as_date(end)
    if start > end:
        raise ValueError("start no puede ser posterior a end")
    loaded_dates = {(point_id, _as_date(day)) for point_id, day in loaded}
    records = points[POINT_COLUMNS].to_dict("records")
    records = sorted(records, key=lambda row: str(row["point_id"]))
    groups: dict[tuple[date, date], list[dict]] = defaultdict(list)
    for record in records:
        point_id = record["point_id"]
        point = {
            "point_id": point_id,
            "division_id": record["division_id"],
            "latitude": float(record["latitude"]),
            "longitude": float(record["longitude"]),
        }
        run_start = None
        current = start
        while current <= end:
            missing = (point_id, current) not in loaded_dates
            if missing and run_start is None:
                run_start = current
            if not missing and run_start is not None:
                groups[(run_start, current - timedelta(days=1))].append(point)
                run_start = None
            current += timedelta(days=1)
        if run_start is not None:
            groups[(run_start, end)].append(point)
    work = []
    for (range_start, range_end), group_points in sorted(groups.items()):
        work.append(
            {
                "start_date": range_start,
                "end_date": range_end,
                "points": pd.DataFrame(group_points, columns=POINT_COLUMNS),
            }
        )
    return work


def _records(points: pd.DataFrame | list[dict]) -> list[dict]:
    """Normaliza una colección de puntos a registros con las cuatro columnas."""
    if isinstance(points, pd.DataFrame):
        records = points[POINT_COLUMNS].to_dict("records")
    else:
        records = list(points)
    return [
        {
            "point_id": record["point_id"],
            "division_id": record["division_id"],
            "latitude": float(record["latitude"]),
            "longitude": float(record["longitude"]),
        }
        for record in records
    ]


def _build_params(records: list[dict], start: date, end: date) -> dict:
    """Parámetros de la petición GET para un lote de puntos."""
    return {
        "latitude": ",".join(str(float(record["latitude"])) for record in records),
        "longitude": ",".join(str(float(record["longitude"])) for record in records),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "timezone": "GMT",
        "models": "era5",
        "daily": ",".join(DAILY_VARIABLES),
        "hourly": ",".join(HOURLY_VARIABLES),
    }


def _url_length(params: dict) -> int:
    """Largo de la URL codificada que produciría ``requests``."""
    return len(ARCHIVE_URL) + 1 + len(urlencode(params))


def plan_batches(
    work: list[dict],
    daily_budget: float,
    *,
    max_points: int = 20,
    max_days: int = 92,
    max_url_length: int = 2000,
) -> list[dict]:
    """Divide el trabajo pendiente en lotes acotados hasta agotar el presupuesto diario."""
    if max_points < 1 or max_days < 1 or max_url_length < 1:
        raise ValueError("los límites del lote deben ser positivos")
    if daily_budget < 0:
        raise ValueError("daily_budget no puede ser negativo")
    ordered = sorted(
        work,
        key=lambda item: (
            _as_date(item["start_date"]),
            _as_date(item["end_date"]),
            tuple(sorted(str(p["point_id"]) for p in _records(item["points"]))),
        ),
    )
    batches: list[dict] = []
    spent = 0.0
    for item in ordered:
        range_start = _as_date(item["start_date"])
        range_end = _as_date(item["end_date"])
        if range_start > range_end:
            raise ValueError("tramo con start posterior a end")
        points = sorted(
            _records(item["points"]), key=lambda record: str(record["point_id"])
        )
        if not points:
            continue
        for chunk_start, chunk_end in date_chunks(range_start, range_end, max_days):
            days = (chunk_end - chunk_start).days + 1
            index = 0
            while index < len(points):
                selected: list[dict] = []
                while len(selected) < max_points and index + len(selected) < len(points):
                    candidate = selected + [points[index + len(selected)]]
                    params = _build_params(candidate, chunk_start, chunk_end)
                    if _url_length(params) > max_url_length:
                        if not selected:
                            raise ValueError("un solo punto excede max_url_length")
                        break
                    selected = candidate
                weight = call_weight(len(selected), days)
                if spent + weight > daily_budget:
                    return batches
                batches.append(
                    {
                        "start_date": chunk_start,
                        "end_date": chunk_end,
                        "points": pd.DataFrame(selected, columns=POINT_COLUMNS),
                    }
                )
                spent += weight
                index += len(selected)
    return batches


def fetch_weather(
    points: pd.DataFrame,
    start: date,
    end: date,
    *,
    limiter: RateLimiter | None = None,
) -> pd.DataFrame:
    """Descarga las respuestas ERA5 de varios puntos y devuelve una fila por punto."""
    start = _as_date(start)
    end = _as_date(end)
    if start > end:
        raise ValueError("start no puede ser posterior a end")
    records = _records(points)
    if not records:
        return pd.DataFrame(columns=BRONZE_COLUMNS)
    params = _build_params(records, start, end)
    days = (end - start).days + 1
    (limiter or _DEFAULT_LIMITER).acquire(call_weight(len(records), days))
    response = api_client.get(ARCHIVE_URL, label="open-meteo", params=params)
    try:
        body = response.json()
    except ValueError:
        raise api_client.ApiError("open-meteo: respuesta JSON inválida") from None
    if isinstance(body, dict):
        items = [body]
    elif isinstance(body, list):
        items = body
    else:
        raise api_client.ApiError("open-meteo: forma de respuesta inesperada")
    if len(items) != len(records):
        raise api_client.ApiError(
            f"open-meteo: se pidieron {len(records)} ubicaciones y llegaron {len(items)}"
        )
    rows = [
        {
            "point_id": record["point_id"],
            "start_date": start,
            "end_date": end,
            "payload": json.dumps(item, ensure_ascii=False),
        }
        for record, item in zip(records, items)
    ]
    return pd.DataFrame(rows, columns=BRONZE_COLUMNS)
