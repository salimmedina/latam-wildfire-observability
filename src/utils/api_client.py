"""GET con reintentos que nunca expone la URL, porque FIRMS lleva la clave en ella."""
import time

import requests


class ApiError(RuntimeError):
    """Fallo de una API externa, con un mensaje sin secretos."""


def get(url: str, *, label: str, params: dict | None = None, attempts: int = 4,
        timeout: int = 120, sleep=time.sleep,
        missing_ok: bool = False) -> requests.Response:
    """Reintenta errores de red, 429 y 5xx. ``label`` identifica la llamada en los errores."""
    reason = ""
    for attempt in range(attempts):
        if attempt:
            sleep(5 * 2 ** (attempt - 1))
        try:
            response = requests.get(url, params=params, timeout=timeout)
        except requests.RequestException as exc:
            reason = type(exc).__name__
            continue
        if response.status_code == 200 or (
            missing_ok and response.status_code == 404
        ):
            return response
        reason = f"HTTP {response.status_code}"
        if response.status_code != 429 and response.status_code < 500:
            break
    raise ApiError(f"{label}: {reason}") from None
