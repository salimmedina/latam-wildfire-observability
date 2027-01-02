"""Qué días de detecciones hay que pedir en cada corrida."""
from collections.abc import Iterable
from datetime import date, timedelta


def pending_days(
    start: date, end: date, loaded: set[tuple[date, str]], sp_range: tuple[date, date], reload_days: int
) -> list[date]:
    """Días sin cargar, los que tienen SP disponible pero solo se cargaron en NRT, y siempre los ``reload_days`` más recientes."""
    reload_from = end - timedelta(days=reload_days - 1)
    pending = []
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        has_sp = (day, "VIIRS_NOAA20_SP") in loaded
        has_nrt = (day, "VIIRS_NOAA20_NRT") in loaded
        sp_available = sp_range[0] <= day <= sp_range[1]
        if not (has_sp or has_nrt) or (sp_available and not has_sp) or day >= reload_from:
            pending.append(day)
    return pending


def contiguous_ranges(days: Iterable[date]) -> list[tuple[date, date]]:
    """Agrupa días ordenados en tramos continuos."""
    ranges: list[tuple[date, date]] = []
    for day in days:
        if ranges and day - ranges[-1][1] == timedelta(days=1):
            ranges[-1] = (ranges[-1][0], day)
        else:
            ranges.append((day, day))
    return ranges
