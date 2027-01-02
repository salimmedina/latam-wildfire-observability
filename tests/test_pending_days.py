from datetime import date

from src.ingestion.pending_days import contiguous_ranges, pending_days

SP, NRT = "VIIRS_NOAA20_SP", "VIIRS_NOAA20_NRT"


def d(day):
    return date(2026, 1, day)


def test_requests_missing_recent_and_newly_scientific_days():
    loaded = {(d(1), SP), (d(2), NRT), (d(4), NRT), (d(5), NRT), (d(6), SP)}
    # 2: ya hay SP. 3: falta. 4: NRT vigente. 5 y 6: recientes.
    assert pending_days(d(1), d(6), loaded, (d(1), d(3)), 2) == [d(2), d(3), d(5), d(6)]


def test_recent_days_are_requested_even_with_sp():
    loaded = {(d(day), SP) for day in range(1, 7)}
    assert pending_days(d(1), d(6), loaded, (d(1), d(6)), 2) == [d(5), d(6)]
    assert pending_days(d(1), d(6), loaded, (d(1), d(6)), 0) == []


def test_first_run_requests_everything():
    assert pending_days(d(1), d(3), set(), (d(1), d(2)), 5) == [d(1), d(2), d(3)]


def test_contiguous_ranges():
    assert contiguous_ranges([d(1), d(2), d(5)]) == [(d(1), d(2)), (d(5), d(5))]
    assert contiguous_ranges([]) == []
