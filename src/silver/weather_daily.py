"""Clima diario ERA5 a partir de las respuestas crudas de Open-Meteo."""
import json
from collections import defaultdict
from datetime import date, datetime

import pandas as pd

WEATHER_COLUMNS = [
    "point_id",
    "division_id",
    "weather_date",
    "temperature_max_c",
    "precipitation_mm",
    "wind_speed_max_kmh",
    "wind_gusts_max_kmh",
    "et0_mm",
    "relative_humidity_min_pct",
    "vpd_max_kpa",
]
VALUE_COLUMNS = WEATHER_COLUMNS[3:]
DAILY_FIELDS = {
    "temperature_2m_max": "temperature_max_c",
    "precipitation_sum": "precipitation_mm",
    "wind_speed_10m_max": "wind_speed_max_kmh",
    "wind_gusts_10m_max": "wind_gusts_max_kmh",
    "et0_fao_evapotranspiration": "et0_mm",
}


def _as_date(value: date | datetime | str) -> date:
    """Convierte una fecha ISO o un objeto temporal a ``date``."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _number(value) -> float | None:
    """Convierte un valor JSON a ``float`` conservando ``None``."""
    return None if value is None else float(value)


def _hourly_extremes(payload: dict) -> dict[date, tuple[float | None, float | None]]:
    """Calcula humedad mínima y VPD máximo por día solo con las 24 horas completas."""
    hourly = payload.get("hourly") or {}
    times = hourly.get("time") or []
    humidity = hourly.get("relative_humidity_2m") or []
    vpd = hourly.get("vapour_pressure_deficit") or []
    buckets: dict[date, list[tuple[int, object, object]]] = defaultdict(list)
    for index, stamp in enumerate(times):
        moment = datetime.fromisoformat(str(stamp))
        rh = humidity[index] if index < len(humidity) else None
        deficit = vpd[index] if index < len(vpd) else None
        buckets[moment.date()].append((moment.hour, rh, deficit))
    extremes: dict[date, tuple[float | None, float | None]] = {}
    for day, entries in buckets.items():
        hours = {hour for hour, _, _ in entries}
        complete = (
            len(entries) == 24
            and hours == set(range(24))
            and all(rh is not None and deficit is not None for _, rh, deficit in entries)
        )
        if complete:
            extremes[day] = (
                float(min(rh for _, rh, _ in entries)),
                float(max(deficit for _, _, deficit in entries)),
            )
        else:
            extremes[day] = (None, None)
    return extremes


def _payload_rows(point_id: str, payload: dict) -> list[dict]:
    """Extrae una fila por día desde el JSON de un punto."""
    daily = payload.get("daily") or {}
    times = daily.get("time") or []
    arrays = {field: daily.get(field) or [] for field in DAILY_FIELDS}
    hourly = _hourly_extremes(payload)
    rows = []
    for index, stamp in enumerate(times):
        day = _as_date(stamp)
        rh_min, vpd_max = hourly.get(day, (None, None))
        row = {
            "point_id": point_id,
            "weather_date": day,
            "relative_humidity_min_pct": rh_min,
            "vpd_max_kpa": vpd_max,
        }
        for field, column in DAILY_FIELDS.items():
            values = arrays[field]
            raw = values[index] if index < len(values) else None
            row[column] = _number(raw)
        rows.append(row)
    return rows


def daily_weather(responses: pd.DataFrame, points: pd.DataFrame) -> pd.DataFrame:
    """Transforma respuestas bronze en clima diario; gana el ``ingested_at`` más reciente."""
    if responses.empty:
        return pd.DataFrame(columns=WEATHER_COLUMNS)
    divisions = points.set_index("point_id")["division_id"].to_dict()
    ingested = pd.to_datetime(responses["ingested_at"], utc=True)
    ordered = responses.assign(_ingested_at=ingested).sort_values(
        "_ingested_at", kind="stable"
    )
    latest: dict[tuple[str, date], dict] = {}
    for row in ordered.itertuples(index=False):
        point_id = row.point_id
        if point_id not in divisions:
            raise ValueError(f"point_id desconocido: {point_id}")
        payload = row.payload
        if isinstance(payload, str):
            payload = json.loads(payload)
        for record in _payload_rows(point_id, payload):
            record["division_id"] = divisions[point_id]
            latest[(point_id, record["weather_date"])] = record
    rows = [
        record
        for record in latest.values()
        if any(record[column] is not None for column in VALUE_COLUMNS)
    ]
    if not rows:
        return pd.DataFrame(columns=WEATHER_COLUMNS)
    result = pd.DataFrame(rows)
    result = result.sort_values(["point_id", "weather_date"], kind="stable")
    result = result.reset_index(drop=True)
    for column in VALUE_COLUMNS:
        result[column] = result[column].astype(float)
    return result[WEATHER_COLUMNS]
