"""Cliente de Open-Meteo Archive (ERA5) para clima diario."""
from datetime import date, timedelta

from src.utils import api_client

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
DAILY_VARIABLES = (
    "temperature_2m_max",
    "precipitation_sum",
    "wind_speed_10m_max",
    "wind_gusts_10m_max",
    "et0_fao_evapotranspiration",
    "relative_humidity_2m_min",
    "vapour_pressure_deficit_max",
)


def _params(points: list[dict], start: date, end: date) -> dict:
    """Parámetros de la petición con todos los puntos y las variables diarias."""
    return {
        "latitude": ",".join(str(float(point["latitude"])) for point in points),
        "longitude": ",".join(str(float(point["longitude"])) for point in points),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "timezone": "GMT",
        "models": "era5",
        "daily": ",".join(DAILY_VARIABLES),
    }


def fetch_weather(points: list[dict], start: date, end: date) -> list[dict]:
    """Descarga el clima diario de todos los puntos en una sola petición."""
    if start > end:
        raise ValueError("start no puede ser posterior a end")
    if not points:
        return []
    params = _params(points, start, end)
    response = api_client.get(ARCHIVE_URL, label="open-meteo", params=params)
    try:
        body = response.json(parse_float=str, parse_int=str)
    except ValueError:
        raise api_client.ApiError("open-meteo: respuesta JSON inválida") from None
    if isinstance(body, dict):
        items = [body]
    elif isinstance(body, list):
        items = body
    else:
        raise api_client.ApiError("open-meteo: forma de respuesta inesperada")
    if len(items) != len(points):
        raise api_client.ApiError(
            f"open-meteo: se pidieron {len(points)} ubicaciones y llegaron {len(items)}"
        )
    expected_days = [
        (start + timedelta(days=offset)).isoformat()
        for offset in range((end - start).days + 1)
    ]
    for item in items:
        if not isinstance(item, dict):
            raise api_client.ApiError("open-meteo: forma de respuesta inesperada")
        daily = item.get("daily")
        if not isinstance(daily, dict):
            raise api_client.ApiError("open-meteo: falta el bloque daily")
        if daily.get("time") != expected_days:
            raise api_client.ApiError("open-meteo: los días de la respuesta no coinciden")
        for variable in DAILY_VARIABLES:
            values = daily.get(variable)
            if not isinstance(values, list) or len(values) != len(expected_days):
                raise api_client.ApiError(
                    f"open-meteo: falta o está incompleta la variable {variable}"
                )
    return [
        {"point_id": point["point_id"], **item}
        for point, item in zip(points, items)
    ]
