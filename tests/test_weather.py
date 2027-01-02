"""Pruebas de descarga de clima Open-Meteo a landing y registro de extracciones."""
import json
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path

import pytest
import requests

from src.ingestion import weather
from src.ingestion.extractions import loaded_days
from src.ingestion.nasa_firms_api import PRODUCT_SP
from src.utils import api_client
from src.utils.api_client import ApiError

VARIABLES = [
    "temperature_2m_max",
    "precipitation_sum",
    "wind_speed_10m_max",
    "wind_gusts_10m_max",
    "et0_fao_evapotranspiration",
    "relative_humidity_2m_min",
    "vapour_pressure_deficit_max",
]


class _Raw:
    """Token JSON que se escribe tal cual, para conservar el texto de la API."""

    def __init__(self, text: str) -> None:
        self.text = text


def _dump(value) -> str:
    if isinstance(value, _Raw):
        return value.text
    if isinstance(value, dict):
        parts = [f"{json.dumps(key)}: {_dump(item)}" for key, item in value.items()]
        return "{" + ", ".join(parts) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(_dump(item) for item in value) + "]"
    return json.dumps(value)


class _Response:
    def __init__(self, text: str, status_code: int = 200) -> None:
        self.text = text
        self.status_code = status_code

    def json(self, **kwargs):
        return json.loads(self.text, **kwargs)


def _points(*point_ids: str) -> list[dict]:
    return [
        {
            "point_id": point_id,
            "division_id": f"D-{point_id}",
            "latitude": -33.45 + index,
            "longitude": -70.67 - index,
        }
        for index, point_id in enumerate(point_ids)
    ]


def _days(start: date, end: date) -> list[str]:
    return [
        (start + timedelta(days=offset)).isoformat()
        for offset in range((end - start).days + 1)
    ]


def _valid_response(points: list[dict], start: date, end: date) -> _Response:
    days = _days(start, end)
    items = []
    for point_index, point in enumerate(points):
        daily = {"time": days}
        for index, variable in enumerate(VARIABLES):
            daily[variable] = [
                _Raw(f"{point_index + index + 1}.5") for _ in days
            ]
        items.append(
            {
                "latitude": _Raw(f"{point['latitude'] + 0.01:.2f}"),
                "longitude": _Raw(f"{point['longitude'] - 0.01:.2f}"),
                "daily": daily,
            }
        )
    body = items[0] if len(points) == 1 else items
    return _Response(_dump(body))


def _response_for(points: list[dict]):
    def make(params: dict) -> _Response:
        start = date.fromisoformat(params["start_date"])
        end = date.fromisoformat(params["end_date"])
        return _valid_response(points, start, end)

    return make


def _fake_requests(monkeypatch, responses):
    calls: list[dict] = []
    items = iter(responses)

    def fake_get(url, **kwargs):
        params = kwargs.get("params")
        calls.append(params)
        item = next(items)
        if callable(item):
            item = item(params)
        return item

    monkeypatch.setattr(requests, "get", fake_get)
    return calls


def _seed_extraction(
    landing, start: date, end: date, extracted_at: str
) -> tuple:
    """Registro viejo con un archivo de clima cuyos valores son todos nulos."""
    folder = Path(f"{start.year:04d}") / f"{start.month:02d}"
    weather_dir = landing / "weather" / folder
    weather_dir.mkdir(parents=True)
    data_path = weather_dir / "old_weather.json"
    daily = {"time": _days(start, end)}
    daily.update(
        {variable: [None for _ in _days(start, end)] for variable in VARIABLES}
    )
    data_path.write_text(
        json.dumps({"point_id": "P1", "daily": daily}) + "\n", encoding="utf-8"
    )
    extractions = landing / "extractions" / folder
    extractions.mkdir(parents=True)
    record = {
        "source": "open_meteo",
        "product": "era5",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "row_count": 1,
        "file": str(data_path),
        "extracted_at": extracted_at,
    }
    record_path = extractions / "old.json"
    record_path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    return record_path, data_path


@pytest.fixture(autouse=True)
def _no_retry_wait(monkeypatch):
    monkeypatch.setattr(
        api_client, "get", partial(api_client.get, sleep=lambda seconds: None)
    )


@pytest.fixture(autouse=True)
def sleeps(monkeypatch):
    calls: list[float] = []
    monkeypatch.setattr(weather, "sleep", lambda seconds: calls.append(seconds))
    return calls


def test_weather_file_has_one_line_per_point_with_api_text_values(
    monkeypatch, tmp_path, sleeps
):
    points = _points("P2", "P1")
    start, end = date(2025, 1, 1), date(2025, 1, 2)
    days = _days(start, end)
    items = []
    for index, point in enumerate(points):
        daily = {
            "time": days,
            "temperature_2m_max": [_Raw("0.00"), _Raw("12.5")],
            "precipitation_sum": [_Raw("null"), _Raw("0.0")],
            "wind_speed_10m_max": [_Raw("3.25"), _Raw("-4.5")],
            "wind_gusts_10m_max": [_Raw("5"), _Raw("6.75")],
            "et0_fao_evapotranspiration": [_Raw("0.00"), _Raw("0.00")],
            "relative_humidity_2m_min": [_Raw("40"), _Raw("55.5")],
            "vapour_pressure_deficit_max": [_Raw("0.8"), _Raw("null")],
        }
        if index == 1:
            daily["precipitation_sum"] = [_Raw("1.25"), _Raw("null")]
        items.append(
            {
                "latitude": _Raw(f"{-33.4 - index:.2f}"),
                "longitude": _Raw(f"{-70.6 - index:.2f}"),
                "elevation": _Raw(f"{500 + index}"),
                "daily": daily,
            }
        )
    text = _dump(items)
    expected = json.loads(text, parse_float=str, parse_int=str)
    _fake_requests(monkeypatch, [_Response(text)])
    landing = tmp_path / "landing"

    records = weather.download_weather(points, start, end, 14, landing)

    assert len(records) == 1
    record_path = records[0]
    assert record_path.parent == landing / "extractions" / "2025" / "01"
    record_lines = record_path.read_text(encoding="utf-8").splitlines()
    assert len(record_lines) == 1
    record = json.loads(record_lines[0])
    assert set(record) == {
        "source", "product", "start_date", "end_date",
        "row_count", "file", "extracted_at",
    }
    assert record["source"] == "open_meteo"
    assert record["product"] == "era5"
    assert record["start_date"] == "2025-01-01"
    assert record["end_date"] == "2025-01-02"
    assert record["row_count"] == 2

    data_path = Path(record["file"])
    assert data_path.exists()
    assert data_path.parent == landing / "weather" / "2025" / "01"
    assert data_path.name == record_path.name
    rows = [
        json.loads(line)
        for line in data_path.read_text(encoding="utf-8").splitlines()
    ]
    assert len(rows) == 2
    assert [row["point_id"] for row in rows] == ["P2", "P1"]
    for row, item in zip(rows, expected):
        assert {key: value for key, value in row.items() if key != "point_id"} == item
    assert rows[0]["daily"]["temperature_2m_max"][0] == "0.00"
    assert rows[0]["daily"]["precipitation_sum"][0] is None
    assert rows[1]["daily"]["precipitation_sum"][0] == "1.25"
    assert isinstance(rows[0]["daily"]["wind_gusts_10m_max"][0], str)
    assert sleeps == []


def test_request_has_seven_daily_variables_without_hourly(
    monkeypatch, tmp_path
):
    points = _points("P1", "P2")
    start, end = date(2025, 1, 1), date(2025, 1, 2)
    calls = _fake_requests(monkeypatch, [_valid_response(points, start, end)])

    weather.download_weather(points, start, end, 14, tmp_path / "landing")

    assert len(calls) == 1
    params = calls[0]
    assert params["latitude"] == "-33.45,-32.45"
    assert params["longitude"] == "-70.67,-71.67"
    assert params["start_date"] == "2025-01-01"
    assert params["end_date"] == "2025-01-02"
    assert params["timezone"] == "GMT"
    assert params["models"] == "era5"
    assert params["daily"].split(",") == VARIABLES
    assert "hourly" not in params


def test_failed_second_request_resumes_with_only_remaining_days(
    monkeypatch, tmp_path
):
    points = _points("P1")
    start, end = date(2025, 1, 1), date(2025, 4, 10)
    first_calls = _fake_requests(
        monkeypatch,
        [_response_for(points), _Response("error", status_code=401)],
    )
    landing = tmp_path / "landing"

    with pytest.raises(ApiError):
        weather.download_weather(points, start, end, 0, landing)

    assert len(first_calls) == 2
    assert first_calls[0]["start_date"] == "2025-01-01"
    assert first_calls[0]["end_date"] == "2025-04-02"
    assert first_calls[1]["start_date"] == "2025-04-03"
    assert first_calls[1]["end_date"] == "2025-04-10"
    records = sorted((landing / "extractions").rglob("*.json"))
    assert len(records) == 1
    assert records[0].parent == landing / "extractions" / "2025" / "01"
    record = json.loads(records[0].read_text(encoding="utf-8"))
    assert record["start_date"] == "2025-01-01"
    assert record["end_date"] == "2025-04-02"
    assert record["row_count"] == 1
    first_data = Path(record["file"])
    assert first_data.exists()
    assert first_data.parent == landing / "weather" / "2025" / "01"
    assert len(list((landing / "weather").rglob("*.json"))) == 1
    old_record_text = records[0].read_text(encoding="utf-8")
    old_data_text = first_data.read_text(encoding="utf-8")

    resumed_calls = _fake_requests(monkeypatch, [_response_for(points)])
    resumed = weather.download_weather(points, start, end, 0, landing)

    assert len(resumed_calls) == 1
    assert resumed_calls[0]["start_date"] == "2025-04-03"
    assert resumed_calls[0]["end_date"] == "2025-04-10"
    assert len(resumed) == 1
    assert resumed[0].parent == landing / "extractions" / "2025" / "04"
    new_record = json.loads(resumed[0].read_text(encoding="utf-8"))
    assert new_record["start_date"] == "2025-04-03"
    assert new_record["end_date"] == "2025-04-10"
    assert len(list((landing / "extractions").rglob("*.json"))) == 2
    assert len(list((landing / "weather").rglob("*.json"))) == 2
    assert records[0].read_text(encoding="utf-8") == old_record_text
    assert first_data.read_text(encoding="utf-8") == old_data_text


def test_day_extracted_at_13_days_is_requested_again_in_new_file(
    monkeypatch, tmp_path, sleeps
):
    points = _points("P1")
    day = date(2025, 1, 1)
    landing = tmp_path / "landing"
    old_record, old_data = _seed_extraction(
        landing, day, day, "2025-01-14T12:00:00+00:00"
    )
    old_record_text = old_record.read_text(encoding="utf-8")
    old_data_text = old_data.read_text(encoding="utf-8")
    assert loaded_days(landing, "open_meteo", 14) == set()
    calls = _fake_requests(monkeypatch, [_valid_response(points, day, day)])

    records = weather.download_weather(points, day, day, 14, landing)

    assert len(calls) == 1
    assert len(records) == 1
    assert records[0] != old_record
    assert records[0].parent == landing / "extractions" / "2025" / "01"
    record = json.loads(records[0].read_text(encoding="utf-8"))
    assert record["start_date"] == "2025-01-01"
    assert record["end_date"] == "2025-01-01"
    assert record["row_count"] == 1
    new_data = Path(record["file"])
    assert new_data.exists()
    assert new_data != old_data
    assert len(list((landing / "extractions").rglob("*.json"))) == 2
    assert len(list((landing / "weather").rglob("*.json"))) == 2
    assert old_record.read_text(encoding="utf-8") == old_record_text
    assert old_data.read_text(encoding="utf-8") == old_data_text


def test_day_extracted_at_14_days_is_not_requested_even_with_nulls(
    monkeypatch, tmp_path, sleeps
):
    points = _points("P1")
    day = date(2025, 1, 1)
    landing = tmp_path / "landing"
    old_record, old_data = _seed_extraction(
        landing, day, day, "2025-01-15T12:00:00+00:00"
    )
    assert loaded_days(landing, "open_meteo", 14) == {(day, "era5")}

    def fail(*args, **kwargs):
        raise AssertionError("no debe pedir un día ya cargado")

    monkeypatch.setattr(requests, "get", fail)
    records = weather.download_weather(points, day, day, 14, landing)

    assert records == []
    assert sleeps == []
    assert list((landing / "extractions").rglob("*.json")) == [old_record]
    assert list((landing / "weather").rglob("*.json")) == [old_data]


@pytest.mark.parametrize(
    "case",
    [
        "invalid_json",
        "shape",
        "two_locations_for_one",
        "one_location_for_two",
        "time_short",
        "time_extra",
        "time_swapped",
        "missing_daily",
        "missing_variable",
        "short_variable",
        "long_variable",
    ],
)
def test_malformed_response_writes_nothing(monkeypatch, tmp_path, case):
    points = _points("P1", "P2") if case == "one_location_for_two" else _points("P1")
    start, end = date(2025, 1, 1), date(2025, 1, 2)
    days = _days(start, end)

    def item():
        return {
            "latitude": _Raw("-33.45"),
            "longitude": _Raw("-70.67"),
            "daily": {
                "time": list(days),
                "temperature_2m_max": [_Raw("1.0"), _Raw("2.0")],
                "precipitation_sum": [_Raw("0.0"), _Raw("0.0")],
                "wind_speed_10m_max": [_Raw("1.0"), _Raw("2.0")],
                "wind_gusts_10m_max": [_Raw("1.0"), _Raw("2.0")],
                "et0_fao_evapotranspiration": [_Raw("1.0"), _Raw("2.0")],
                "relative_humidity_2m_min": [_Raw("1.0"), _Raw("2.0")],
                "vapour_pressure_deficit_max": [_Raw("1.0"), _Raw("2.0")],
            },
        }

    if case == "invalid_json":
        response = _Response("{invalido")
    elif case == "shape":
        response = _Response('"texto"')
    elif case == "two_locations_for_one":
        response = _Response(_dump([item(), item()]))
    elif case == "one_location_for_two":
        response = _Response(_dump(item()))
    elif case == "time_short":
        body = item()
        body["daily"]["time"] = days[:1]
        for variable in VARIABLES:
            body["daily"][variable] = [_Raw("1.0")]
        response = _Response(_dump(body))
    elif case == "time_extra":
        body = item()
        body["daily"]["time"] = days + ["2025-01-03"]
        for variable in VARIABLES:
            body["daily"][variable].append(_Raw("3.0"))
        response = _Response(_dump(body))
    elif case == "time_swapped":
        body = item()
        body["daily"]["time"] = list(reversed(days))
        response = _Response(_dump(body))
    elif case == "missing_daily":
        body = item()
        del body["daily"]
        response = _Response(_dump(body))
    elif case == "missing_variable":
        body = item()
        del body["daily"]["wind_speed_10m_max"]
        response = _Response(_dump(body))
    elif case == "short_variable":
        body = item()
        body["daily"]["precipitation_sum"] = [_Raw("0.0")]
        response = _Response(_dump(body))
    else:
        body = item()
        body["daily"]["temperature_2m_max"].append(_Raw("3.0"))
        response = _Response(_dump(body))

    _fake_requests(monkeypatch, [response])
    landing = tmp_path / "landing"

    with pytest.raises(ApiError):
        weather.download_weather(points, start, end, 14, landing)

    assert not (landing / "weather").exists()
    assert not (landing / "extractions").exists()
    if landing.exists():
        assert list(landing.rglob("*.json")) == []


def test_weather_and_firms_records_do_not_mix(tmp_path):
    landing = tmp_path / "landing"
    extractions = landing / "extractions" / "2025" / "01"
    extractions.mkdir(parents=True)
    (extractions / "firms.json").write_text(
        json.dumps(
            {
                "source": "firms",
                "product": PRODUCT_SP,
                "start_date": "2025-01-01",
                "end_date": "2025-01-02",
                "extracted_at": "2025-02-01T12:00:00+00:00",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (extractions / "weather.json").write_text(
        json.dumps(
            {
                "source": "open_meteo",
                "product": "era5",
                "start_date": "2025-01-05",
                "end_date": "2025-01-06",
                "extracted_at": "2025-02-01T12:00:00+00:00",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    assert loaded_days(landing, "firms", 1) == {
        (date(2025, 1, 1), PRODUCT_SP),
        (date(2025, 1, 2), PRODUCT_SP),
    }
    assert loaded_days(landing, "open_meteo", 14) == {
        (date(2025, 1, 5), "era5"),
        (date(2025, 1, 6), "era5"),
    }


def test_wait_only_between_requests(monkeypatch, tmp_path):
    points = _points("P1")
    start = date(2025, 1, 1)
    end = start + timedelta(days=199)
    events = []

    def record_sleep(seconds):
        events.append(("sleep", seconds))

    def fake_get(url, **kwargs):
        params = kwargs["params"]
        events.append(("api", params["start_date"], params["end_date"]))
        return _valid_response(
            points,
            date.fromisoformat(params["start_date"]),
            date.fromisoformat(params["end_date"]),
        )

    monkeypatch.setattr(weather, "sleep", record_sleep)
    monkeypatch.setattr(requests, "get", fake_get)

    records = weather.download_weather(points, start, end, 0, tmp_path / "landing")

    assert len(records) == 3
    assert events == [
        ("api", "2025-01-01", "2025-04-02"),
        ("sleep", 15),
        ("api", "2025-04-03", "2025-07-03"),
        ("sleep", 15),
        ("api", "2025-07-04", "2025-07-19"),
    ]
    assert weather.REQUEST_INTERVAL_SECONDS == 15
    assert [
        record.parent.relative_to(tmp_path / "landing" / "extractions").as_posix()
        for record in records
    ] == ["2025/01", "2025/04", "2025/07"]


def test_end_is_capped_at_yesterday_utc(monkeypatch, tmp_path):
    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 1, 10, 12, 0, tzinfo=tz)

    monkeypatch.setattr(weather, "datetime", FixedDateTime)
    points = _points("P1")
    calls = _fake_requests(monkeypatch, [_response_for(points)])
    landing = tmp_path / "landing"

    records = weather.download_weather(
        points, date(2026, 1, 5), date(2026, 1, 20), 0, landing
    )

    assert len(records) == 1
    assert calls[0]["start_date"] == "2026-01-05"
    assert calls[0]["end_date"] == "2026-01-09"
    record = json.loads(records[0].read_text(encoding="utf-8"))
    assert record["end_date"] == "2026-01-09"

    def fail(*args, **kwargs):
        raise AssertionError("no debe pedir días futuros")

    monkeypatch.setattr(requests, "get", fail)
    assert weather.download_weather(
        points, date(2026, 1, 10), date(2026, 1, 20), 0, tmp_path / "other"
    ) == []
