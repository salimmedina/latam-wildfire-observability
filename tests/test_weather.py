import json
from datetime import date, timedelta

import pandas as pd
import pytest

from src.ingestion import open_meteo_api
from src.silver.weather_daily import WEATHER_COLUMNS, daily_weather
from src.utils.api_client import ApiError


def _points(ids: list[str], latitude: float = -33.45, longitude: float = -70.67) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "point_id": point_id,
                "division_id": f"D-{point_id}",
                "latitude": latitude + index,
                "longitude": longitude - index,
            }
            for index, point_id in enumerate(ids)
        ],
        columns=["point_id", "division_id", "latitude", "longitude"],
    )


def _days(start: str, count: int) -> list[str]:
    first = date.fromisoformat(start)
    return [(first + timedelta(days=offset)).isoformat() for offset in range(count)]


def _hourly(
    days: list[str],
    rh_values: dict[tuple[str, int], object] | None = None,
    vpd_values: dict[tuple[str, int], object] | None = None,
    skip: set[tuple[str, int]] | None = None,
) -> dict:
    rh_values = rh_values or {}
    vpd_values = vpd_values or {}
    skip = skip or set()
    times, rh, vpd = [], [], []
    for day in days:
        for hour in range(24):
            if (day, hour) in skip:
                continue
            times.append(f"{day}T{hour:02d}:00")
            rh.append(rh_values.get((day, hour), float(hour + 30)))
            vpd.append(vpd_values.get((day, hour), round(hour / 10, 1)))
    return {
        "time": times,
        "relative_humidity_2m": rh,
        "vapour_pressure_deficit": vpd,
    }


def _payload(day_rows: list[tuple], hourly: dict) -> dict:
    return {
        "daily": {
            "time": [row[0] for row in day_rows],
            "temperature_2m_max": [row[1] for row in day_rows],
            "precipitation_sum": [row[2] for row in day_rows],
            "wind_speed_10m_max": [row[3] for row in day_rows],
            "wind_gusts_10m_max": [row[4] for row in day_rows],
            "et0_fao_evapotranspiration": [row[5] for row in day_rows],
        },
        "hourly": hourly,
    }


def _row(day: str, temp: float | None = 25.0) -> tuple:
    shift = int(day[-2:])
    return (
        day,
        None if temp is None else temp + shift,
        float(shift),
        10.0 + shift,
        30.0 + shift,
        5.0 + shift / 10,
    )


def test_call_weight_applies_minimums_and_location_count():
    assert open_meteo_api.call_weight(1, 1) == 1.0
    assert open_meteo_api.call_weight(1, 14) == 1.0
    assert open_meteo_api.call_weight(1, 28) == 2.0
    assert open_meteo_api.call_weight(3, 7) == 3.0
    assert open_meteo_api.call_weight(2, 28, variables=20) == pytest.approx(8.0)
    assert open_meteo_api.call_weight(4, 30, variables=15) == pytest.approx(4 * (30 / 14) * 1.5)
    assert open_meteo_api.call_weight(0, 30) == 0.0


def test_pending_ranges_groups_points_with_same_contiguous_missing_span():
    points = _points(["P2", "P1", "P3", "P4"])
    start, end = date(2024, 1, 1), date(2024, 1, 4)
    loaded = {
        ("P1", date(2024, 1, 2)),
        ("P3", date(2024, 1, 2)),
    } | {("P4", date(2024, 1, day)) for day in range(1, 5)}
    work = open_meteo_api.pending_ranges(points, start, end, loaded)
    summary = [
        (
            item["start_date"],
            item["end_date"],
            list(item["points"]["point_id"]),
        )
        for item in work
    ]
    assert summary == [
        (date(2024, 1, 1), date(2024, 1, 1), ["P1", "P3"]),
        (date(2024, 1, 1), date(2024, 1, 4), ["P2"]),
        (date(2024, 1, 3), date(2024, 1, 4), ["P1", "P3"]),
    ]
    assert all(list(item["points"].columns) == open_meteo_api.POINT_COLUMNS for item in work)


def test_pending_ranges_without_loaded_groups_all_points_sorted():
    points = _points(["P2", "P1"])
    work = open_meteo_api.pending_ranges(points, date(2024, 1, 1), date(2024, 1, 3), set())
    assert len(work) == 1
    assert list(work[0]["points"]["point_id"]) == ["P1", "P2"]
    assert work[0]["start_date"] == date(2024, 1, 1)
    assert work[0]["end_date"] == date(2024, 1, 3)


def test_pending_ranges_returns_empty_when_everything_is_loaded():
    points = _points(["P1"])
    loaded = {("P1", date(2024, 1, day)) for day in (1, 2)}
    assert open_meteo_api.pending_ranges(
        points, date(2024, 1, 1), date(2024, 1, 2), loaded
    ) == []


def test_plan_batches_splits_payload_by_points_and_days_and_bounds_url():
    points = _points([f"P{index:02d}" for index in range(45)])
    work = open_meteo_api.pending_ranges(
        points, date(2024, 1, 1), date(2024, 12, 31), set()
    )
    batches = open_meteo_api.plan_batches(work, daily_budget=10_000)
    repeated = open_meteo_api.plan_batches(work, daily_budget=10_000)
    assert [(b["start_date"], b["end_date"], list(b["points"]["point_id"])) for b in batches] == [
        (b["start_date"], b["end_date"], list(b["points"]["point_id"])) for b in repeated
    ]
    assert all(len(item["points"]) <= 20 for item in batches)
    for batch in batches:
        days = (batch["end_date"] - batch["start_date"]).days + 1
        assert 1 <= days <= 92
        params = open_meteo_api._build_params(
            batch["points"].to_dict("records"), batch["start_date"], batch["end_date"]
        )
        assert open_meteo_api._url_length(params) <= 2000
    covered = set()
    for batch in batches:
        for point_id in batch["points"]["point_id"]:
            current = batch["start_date"]
            while current <= batch["end_date"]:
                assert (point_id, current) not in covered
                covered.add((point_id, current))
                current += timedelta(days=1)
    expected = {
        (point_id, date(2024, 1, 1) + timedelta(days=offset))
        for point_id in points["point_id"]
        for offset in range(366)
    }
    assert covered == expected
    narrow = open_meteo_api.plan_batches(
        work, daily_budget=10_000, max_url_length=350
    )
    assert narrow
    assert all(len(item["points"]) < 20 for item in narrow)
    for batch in narrow:
        params = open_meteo_api._build_params(
            batch["points"].to_dict("records"), batch["start_date"], batch["end_date"]
        )
        assert open_meteo_api._url_length(params) <= 350


def test_plan_batches_stops_before_budget_and_resumes_without_gaps():
    points = _points([f"P{index:02d}" for index in range(45)])
    start, end = date(2024, 1, 1), date(2024, 1, 20)
    budget = 60.0
    work = open_meteo_api.pending_ranges(points, start, end, set())
    first_round = open_meteo_api.plan_batches(work, daily_budget=budget)
    assert len(first_round) == 2
    total_weight = sum(
        open_meteo_api.call_weight(
            len(batch["points"]),
            (batch["end_date"] - batch["start_date"]).days + 1,
        )
        for batch in first_round
    )
    assert total_weight <= budget
    remaining_weight = open_meteo_api.call_weight(
        len(points) - sum(len(batch["points"]) for batch in first_round),
        (end - start).days + 1,
    )
    assert total_weight + remaining_weight > budget

    loaded: set[tuple[str, date]] = set()
    rounds = 0
    while True:
        work = open_meteo_api.pending_ranges(points, start, end, loaded)
        if not work:
            break
        batches = open_meteo_api.plan_batches(work, daily_budget=budget)
        assert batches
        spent = 0.0
        for batch in batches:
            days = (batch["end_date"] - batch["start_date"]).days + 1
            spent += open_meteo_api.call_weight(len(batch["points"]), days)
            assert spent <= budget
            for point_id in batch["points"]["point_id"]:
                current = batch["start_date"]
                while current <= batch["end_date"]:
                    assert (point_id, current) not in loaded
                    loaded.add((point_id, current))
                    current += timedelta(days=1)
        rounds += 1
        assert rounds < 50
    assert len(loaded) == len(points) * ((end - start).days + 1)


def test_rate_limiter_waits_for_minute_and_hour_windows():
    now = [0.0]
    sleeps: list[float] = []

    def clock() -> float:
        return now[0]

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    minute_limiter = open_meteo_api.RateLimiter(clock=clock, sleep=sleep)
    minute_limiter.acquire(400)
    minute_limiter.acquire(400)
    assert sleeps == [pytest.approx(60.0)]
    minute_limiter.acquire(100)
    assert now[0] == pytest.approx(60.0)
    assert len(sleeps) == 1

    now[0] = 0.0
    sleeps.clear()
    hour_limiter = open_meteo_api.RateLimiter(clock=clock, sleep=sleep)
    for _ in range(10):
        hour_limiter.acquire(500)
    assert sleeps == [pytest.approx(60.0)] * 8 + [pytest.approx(3120.0)]
    assert now[0] == pytest.approx(3600.0)
    with pytest.raises(ValueError):
        hour_limiter.acquire(501)


class _FakeResponse:
    def __init__(self, body) -> None:
        self._body = body

    def json(self):
        return self._body


class _RecordingLimiter:
    def __init__(self) -> None:
        self.weights: list[float] = []

    def acquire(self, weight: float) -> None:
        self.weights.append(weight)


def test_fetch_weather_single_location_object_shape(monkeypatch):
    calls = []
    body = {"latitude": -33.45, "daily": {"time": ["2024-01-01"]}, "hourly": {}}

    def fake_get(url, *, label, params=None, **kwargs):
        calls.append((url, label, params))
        return _FakeResponse(body)

    monkeypatch.setattr(open_meteo_api.api_client, "get", fake_get)
    limiter = _RecordingLimiter()
    points = _points(["P1"])
    result = open_meteo_api.fetch_weather(
        points, date(2024, 1, 1), date(2024, 1, 2), limiter=limiter
    )
    assert list(result.columns) == ["point_id", "start_date", "end_date", "payload"]
    assert len(result) == 1
    row = result.iloc[0]
    assert row["point_id"] == "P1"
    assert type(row["start_date"]) is date and row["start_date"] == date(2024, 1, 1)
    assert type(row["end_date"]) is date and row["end_date"] == date(2024, 1, 2)
    assert json.loads(row["payload"]) == body
    assert len(calls) == 1
    url, label, params = calls[0]
    assert url == open_meteo_api.ARCHIVE_URL
    assert label
    assert params == {
        "latitude": "-33.45",
        "longitude": "-70.67",
        "start_date": "2024-01-01",
        "end_date": "2024-01-02",
        "timezone": "GMT",
        "models": "era5",
        "daily": (
            "temperature_2m_max,precipitation_sum,wind_speed_10m_max,"
            "wind_gusts_10m_max,et0_fao_evapotranspiration"
        ),
        "hourly": "relative_humidity_2m,vapour_pressure_deficit",
    }
    assert limiter.weights == [pytest.approx(open_meteo_api.call_weight(1, 2))]


def test_fetch_weather_multiple_locations_keep_request_order(monkeypatch):
    bodies = [
        {"latitude": -33.45, "daily": {"time": ["2024-01-01"]}},
        {"latitude": -32.45, "daily": {"time": ["2024-01-01"]}},
    ]

    def fake_get(url, *, label, params=None, **kwargs):
        return _FakeResponse(bodies)

    monkeypatch.setattr(open_meteo_api.api_client, "get", fake_get)
    limiter = _RecordingLimiter()
    points = _points(["P2", "P1"])
    result = open_meteo_api.fetch_weather(
        points, date(2024, 1, 1), date(2024, 1, 15), limiter=limiter
    )
    assert list(result["point_id"]) == ["P2", "P1"]
    assert [json.loads(value) for value in result["payload"]] == bodies
    assert limiter.weights == [
        pytest.approx(open_meteo_api.call_weight(2, 15))
    ]


@pytest.mark.parametrize(
    "point_ids,body",
    [
        (["P1", "P2"], {"latitude": -33.45}),
        (["P1"], [{"latitude": -33.45}, {"latitude": -32.45}]),
    ],
)
def test_fetch_weather_rejects_mismatched_location_count(monkeypatch, point_ids, body):
    monkeypatch.setattr(
        open_meteo_api.api_client,
        "get",
        lambda url, *, label, params=None, **kwargs: _FakeResponse(body),
    )
    with pytest.raises(ApiError):
        open_meteo_api.fetch_weather(
            _points(point_ids),
            date(2024, 1, 1),
            date(2024, 1, 2),
            limiter=_RecordingLimiter(),
        )


def test_fetch_weather_empty_points_does_not_call_api(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("no debe llamar a la API")

    monkeypatch.setattr(open_meteo_api.api_client, "get", fail)
    points = _points([])
    result = open_meteo_api.fetch_weather(points, date(2024, 1, 1), date(2024, 1, 2))
    assert list(result.columns) == ["point_id", "start_date", "end_date", "payload"]
    assert result.empty


def test_daily_weather_maps_daily_values_and_full_hourly_extremes():
    day1, day2 = "2024-01-01", "2024-01-02"
    hourly = _hourly(
        [day1, day2],
        rh_values={(day1, 7): 12.0, (day2, 18): 88.0},
        vpd_values={(day1, 4): 3.4, (day2, 12): 0.2},
    )
    payload = _payload([_row(day1), _row(day2)], hourly)
    responses = pd.DataFrame(
        [
            {
                "point_id": "P1",
                "start_date": date(2024, 1, 1),
                "end_date": date(2024, 1, 2),
                "payload": json.dumps(payload),
                "batch_id": "b1",
                "ingested_at": pd.Timestamp("2024-02-01T00:00:00"),
            }
        ]
    )
    result = daily_weather(responses, _points(["P1"]))
    assert list(result.columns) == WEATHER_COLUMNS
    assert len(result) == 2
    first, second = result.iloc[0], result.iloc[1]
    assert first["point_id"] == "P1"
    assert first["division_id"] == "D-P1"
    assert type(first["weather_date"]) is date
    assert first["weather_date"] == date(2024, 1, 1)
    assert first["temperature_max_c"] == pytest.approx(26.0)
    assert first["precipitation_mm"] == pytest.approx(1.0)
    assert first["wind_speed_max_kmh"] == pytest.approx(11.0)
    assert first["wind_gusts_max_kmh"] == pytest.approx(31.0)
    assert first["et0_mm"] == pytest.approx(5.1)
    assert first["relative_humidity_min_pct"] == pytest.approx(12.0)
    assert first["vpd_max_kpa"] == pytest.approx(3.4)
    assert second["weather_date"] == date(2024, 1, 2)
    assert second["temperature_max_c"] == pytest.approx(27.0)
    assert second["relative_humidity_min_pct"] == pytest.approx(30.0)
    assert second["vpd_max_kpa"] == pytest.approx(2.3)


def test_daily_weather_latest_ingested_at_wins_for_same_point_and_date():
    day1, day2, day3 = "2024-01-01", "2024-01-02", "2024-01-03"
    older = _payload(
        [_row(day1, 10.0), _row(day2, 20.0)],
        _hourly([day1, day2], rh_values={(day2, 0): 99.0}),
    )
    newer = _payload(
        [_row(day2, 30.0), _row(day3, 40.0)],
        _hourly([day2, day3]),
    )
    responses = pd.DataFrame(
        [
            {
                "point_id": "P1",
                "payload": json.dumps(newer),
                "ingested_at": pd.Timestamp("2024-02-02T12:00:00"),
            },
            {
                "point_id": "P1",
                "payload": json.dumps(older),
                "ingested_at": pd.Timestamp("2024-02-01T12:00:00"),
            },
        ]
    )
    result = daily_weather(responses, _points(["P1"]))
    result = result.set_index("weather_date")
    assert list(result.index) == [
        date(2024, 1, 1),
        date(2024, 1, 2),
        date(2024, 1, 3),
    ]
    assert result.loc[date(2024, 1, 1), "temperature_max_c"] == pytest.approx(11.0)
    assert result.loc[date(2024, 1, 2), "temperature_max_c"] == pytest.approx(32.0)
    assert result.loc[date(2024, 1, 2), "relative_humidity_min_pct"] == pytest.approx(30.0)
    assert result.loc[date(2024, 1, 3), "temperature_max_c"] == pytest.approx(43.0)


def test_daily_weather_drops_unpublished_days_and_nulls_incomplete_hourly():
    days = ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]
    hourly = _hourly(
        days,
        rh_values={
            (days[0], hour): None for hour in range(24)
        },
        vpd_values={
            (days[0], hour): None for hour in range(24)
        },
        skip={(days[2], 13)},
    )
    hourly["relative_humidity_2m"][
        hourly["time"].index(f"{days[3]}T05:00")
    ] = None
    payload = _payload(
        [
            (days[0], None, None, None, None, None),
            _row(days[1], 20.0),
            _row(days[2], 30.0),
            _row(days[3], 40.0),
        ],
        hourly,
    )
    responses = pd.DataFrame(
        [
            {
                "point_id": "P1",
                "payload": json.dumps(payload),
                "ingested_at": pd.Timestamp("2024-02-01T00:00:00"),
            }
        ]
    )
    result = daily_weather(responses, _points(["P1"]))
    result = result.set_index("weather_date")
    assert list(result.index) == [
        date(2024, 1, 2),
        date(2024, 1, 3),
        date(2024, 1, 4),
    ]
    assert pd.isna(result.loc[date(2024, 1, 3), "relative_humidity_min_pct"])
    assert pd.isna(result.loc[date(2024, 1, 3), "vpd_max_kpa"])
    assert result.loc[date(2024, 1, 3), "temperature_max_c"] == pytest.approx(33.0)
    assert pd.isna(result.loc[date(2024, 1, 4), "relative_humidity_min_pct"])
    assert pd.isna(result.loc[date(2024, 1, 4), "vpd_max_kpa"])
    assert result.loc[date(2024, 1, 2), "relative_humidity_min_pct"] == pytest.approx(30.0)
    assert result.loc[date(2024, 1, 2), "vpd_max_kpa"] == pytest.approx(2.3)


def test_daily_weather_supports_multiple_points_and_empty_responses():
    day = "2024-01-01"
    payload = _payload([_row(day)], _hourly([day]))
    responses = pd.DataFrame(
        [
            {
                "point_id": point_id,
                "payload": json.dumps(payload),
                "ingested_at": pd.Timestamp("2024-02-01T00:00:00"),
            }
            for point_id in ["P2", "P1"]
        ]
    )
    result = daily_weather(responses, _points(["P1", "P2"]))
    assert list(result["point_id"]) == ["P1", "P2"]
    assert list(result["division_id"]) == ["D-P1", "D-P2"]
    empty = daily_weather(
        pd.DataFrame(columns=["point_id", "payload", "ingested_at"]), _points(["P1"])
    )
    assert list(empty.columns) == WEATHER_COLUMNS
    assert empty.empty
