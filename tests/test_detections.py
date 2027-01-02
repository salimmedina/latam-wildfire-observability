"""Pruebas de descarga de detecciones y registro de extracciones."""
import json
import re
import traceback
from datetime import date, datetime
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from src.ingestion.detections import download_detections
from src.ingestion.extractions import loaded_days
from src.ingestion.nasa_firms_api import (
    NRT_COLUMNS,
    PRODUCT_NRT,
    PRODUCT_SP,
    SP_COLUMNS,
)
from src.utils import api_client
from src.utils.api_client import ApiError

SECRET = "SECRET_FIRMS_KEY_123"
COUNTRY = "Chile"
BBOX = [-76.0, -56.0, -66.0, -17.0]
SP_ROW = [
    "-33.44", "-70.66", "300.10", "1.2", "1.0", "2025-01-01",
    "256", "NOAA-20", "VIIRS", "h", "2.0", "280.50", "12.5", "D", "1",
]
NRT_ROW = SP_ROW[:-1]
ANNUAL_ROW = [
    "-33.44", "-70.66", "300.10", "1.2", "1.0", "2025-01-01",
    "0531", "N20", "VIIRS", "h", "2.0", "280.50", "12.5", "D", "1",
]


def _response(text: str, status_code: int = 200):
    return SimpleNamespace(text=text, status_code=status_code)


def _availability(
    sp_start: str = "2025-01-01",
    sp_end: str = "2025-01-10",
    nrt_start: str = "2025-01-01",
    nrt_end: str = "2025-01-10",
) -> str:
    return (
        "data_id,min_date,max_date\n"
        f"{PRODUCT_SP},{sp_start},{sp_end}\n"
        f"{PRODUCT_NRT},{nrt_start},{nrt_end}\n"
    )


def _csv(columns: list[str], rows: list[list[str]]) -> str:
    return ",".join(columns) + "\n" + "".join(
        ",".join(row) + "\n" for row in rows
    )


def _fake_get(
    calls: list[str],
    area_responses: list,
    availability: str | None = None,
    annual_responses: list | None = None,
):
    responses = iter(area_responses)
    annual = iter(annual_responses or [])

    def fake_get(url, **kwargs):
        calls.append(url)
        if "/data_availability/" in url:
            return _response(availability or _availability())
        if "/data/country/" in url:
            item = next(annual)
        else:
            item = next(responses)
        if callable(item):
            item = item(url)
        if isinstance(item, BaseException):
            raise item
        return item

    return fake_get


@pytest.fixture(autouse=True)
def _no_retry_wait(monkeypatch):
    monkeypatch.setattr(
        api_client, "get", partial(api_client.get, sleep=lambda seconds: None)
    )


def _area_calls(calls: list[str]) -> list[str]:
    return [url for url in calls if "/area/csv/" in url]


def _annual_call_urls(calls: list[str]) -> list[str]:
    return [url for url in calls if "/data/country/" in url]


def _annual_url(year: int, country: str = COUNTRY) -> str:
    return (
        "https://firms.modaps.eosdis.nasa.gov/data/country/viirs-jpss1/"
        f"{year}/viirs-jpss1_{year}_{country}.csv"
    )


def _full_year_availability(year: int) -> str:
    return _availability(
        sp_start=f"{year}-01-01",
        sp_end=f"{year}-12-31",
        nrt_start=f"{year}-01-01",
        nrt_end=f"{year}-12-31",
    )


def _empty_area(url: str):
    columns = NRT_COLUMNS if f"/{PRODUCT_NRT}/" in url else SP_COLUMNS
    return _response(_csv(columns, []))


def _seed_record(
    landing: Path,
    product: str,
    start: str,
    end: str,
    extracted_at: str = "2025-02-01T12:00:00+00:00",
) -> Path:
    path = (
        landing
        / "extractions"
        / start[:4]
        / start[5:7]
        / f"seed_{product}_{start}_{end}.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "source": "firms",
                "product": product,
                "start_date": start,
                "end_date": end,
                "row_count": 1,
                "file": None,
                "extracted_at": extracted_at,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    return path


def test_extraction_record_and_detection_file_match_csv(monkeypatch, tmp_path):
    row2 = [
        "-33.45", "-70.67", "301.20", "1.1", "1.0", "2025-01-01",
        "5", "NOAA-20", "VIIRS", "n", "2.0", "281.00", "10.0", "N", "2",
    ]
    body = _csv(SP_COLUMNS, [SP_ROW, row2])
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [_response(body)],
            availability=_availability(sp_end="2025-01-05", nrt_end="2025-01-05"),
        ),
    )
    landing = tmp_path / "landing"

    paths = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 2), 0, landing
    )

    assert len(paths) == 1
    record_path = paths[0]
    assert record_path.parent == landing / "extractions" / "2025" / "01"
    lines = record_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert set(record) == {
        "source", "product", "start_date", "end_date",
        "row_count", "file", "extracted_at",
    }
    assert record["source"] == "firms"
    assert record["product"] == PRODUCT_SP
    assert record["start_date"] == "2025-01-01"
    assert record["end_date"] == "2025-01-02"
    assert record["row_count"] == 2

    detection_path = Path(record["file"])
    assert detection_path.exists()
    assert detection_path.parent == landing / "detections" / "2025" / "01"
    assert detection_path.name == record_path.name
    assert re.fullmatch(r"[A-Za-z0-9_.-]+", record_path.name)
    detection_lines = detection_path.read_text(encoding="utf-8").splitlines()
    assert len(detection_lines) == record["row_count"]
    rows = [json.loads(line) for line in detection_lines]
    assert list(rows[0]) == SP_COLUMNS
    assert rows == [
        dict(zip(SP_COLUMNS, SP_ROW)),
        dict(zip(SP_COLUMNS, row2)),
    ]
    assert all(isinstance(value, str) for value in rows[0].values())

    extracted_at = datetime.fromisoformat(record["extracted_at"])
    assert extracted_at.tzinfo is not None
    assert extracted_at.utcoffset().total_seconds() == 0


def test_nrt_detection_file_has_null_type(monkeypatch, tmp_path):
    body = _csv(NRT_COLUMNS, [NRT_ROW])
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [_response(body)],
            availability=_availability(
                sp_start="2025-01-05", sp_end="2025-01-05", nrt_end="2025-01-05"
            ),
        ),
    )
    landing = tmp_path / "landing"

    paths = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 2), 0, landing
    )

    record = json.loads(paths[0].read_text(encoding="utf-8"))
    rows = [
        json.loads(line)
        for line in Path(record["file"]).read_text(encoding="utf-8").splitlines()
    ]
    assert rows[0]["type"] is None
    assert list(rows[0]) == SP_COLUMNS
    assert [rows[0][column] for column in NRT_COLUMNS] == NRT_ROW


def test_loaded_days_reads_firms_records_and_ignores_others(tmp_path):
    landing = tmp_path / "landing"
    assert loaded_days(landing, "firms", 1) == set()
    extractions = landing / "extractions" / "2025" / "01"
    extractions.mkdir(parents=True)
    (extractions / "firms.json").write_text(
        json.dumps(
            {
                "source": "firms",
                "product": PRODUCT_SP,
                "start_date": "2025-01-01",
                "end_date": "2025-01-02",
                "extracted_at": "2025-01-03T12:00:00+00:00",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (extractions / "weather.json").write_text(
        json.dumps(
            {
                "source": "weather",
                "product": PRODUCT_SP,
                "start_date": "2025-01-03",
                "end_date": "2025-01-03",
                "extracted_at": "2025-01-04T12:00:00+00:00",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    assert loaded_days(landing, "firms", 1) == {
        (date(2025, 1, 1), PRODUCT_SP),
        (date(2025, 1, 2), PRODUCT_SP),
    }


def test_incomplete_extraction_day_is_requested_again(monkeypatch, tmp_path):
    landing = tmp_path / "landing"
    extractions = landing / "extractions" / "2025" / "01"
    extractions.mkdir(parents=True)
    (extractions / "firms.json").write_text(
        json.dumps(
            {
                "source": "firms",
                "product": PRODUCT_SP,
                "start_date": "2025-01-01",
                "end_date": "2025-01-05",
                "row_count": 10,
                "file": "/landing/detections/2025/01/firms.json",
                "extracted_at": "2025-01-03T12:00:00+00:00",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    body = _csv(SP_COLUMNS, [SP_ROW])
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [_response(body)],
            availability=_availability(sp_end="2025-01-05"),
        ),
    )

    assert loaded_days(landing, "firms", 1) == {
        (date(2025, 1, 1), PRODUCT_SP),
        (date(2025, 1, 2), PRODUCT_SP),
    }
    paths = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 5), 0, landing
    )

    assert len(paths) == 1
    record = json.loads(paths[0].read_text(encoding="utf-8"))
    assert record["start_date"] == "2025-01-03"
    assert record["end_date"] == "2025-01-05"
    assert _area_calls(calls)[0].endswith("/3/2025-01-03")


def test_abandoned_temporary_file_is_ignored(monkeypatch, tmp_path):
    landing = tmp_path / "landing"
    extractions = landing / "extractions" / "2025" / "01"
    extractions.mkdir(parents=True)
    partial = extractions / "_VIIRS_NOAA20_SP_2025-01-01_2025-01-05_2025-01-01.json.tmp"
    partial.write_text(
        '{"source": "firms", "product": "VIIRS_NOAA20_SP", "start_date": "2025-01-01"',
        encoding="utf-8",
    )
    body = _csv(SP_COLUMNS, [SP_ROW])
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(calls, [_response(body)], availability=_availability(sp_end="2025-01-05")),
    )

    assert loaded_days(landing, "firms", 1) == set()
    paths = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 5), 0, landing
    )

    assert len(paths) == 1
    assert len(_area_calls(calls)) == 1
    record = json.loads(paths[0].read_text(encoding="utf-8"))
    assert record["row_count"] == 1
    assert partial.exists()


def test_empty_range_is_registered_and_not_requested_again(monkeypatch, tmp_path):
    body = _csv(SP_COLUMNS, [])
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(calls, [_response(body)], availability=_availability()),
    )
    landing = tmp_path / "landing"

    first = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 5), 0, landing
    )

    assert len(first) == 1
    assert first[0].parent == landing / "extractions" / "2025" / "01"
    record = json.loads(first[0].read_text(encoding="utf-8"))
    assert record["row_count"] == 0
    assert record["file"] is None
    assert not (landing / "detections").exists()
    assert len(_area_calls(calls)) == 1

    second = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 5), 0, landing
    )

    assert second == []
    assert len(_area_calls(calls)) == 1


def test_second_run_does_not_repeat_requests_across_month_and_year_folders(
    monkeypatch, tmp_path
):
    body = _csv(SP_COLUMNS, [SP_ROW])
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [_response(body)] * 6,
            availability=_availability(
                sp_start="2025-12-01",
                sp_end="2026-01-05",
                nrt_start="2025-12-01",
                nrt_end="2026-01-05",
            ),
        ),
    )
    landing = tmp_path / "landing"

    first = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 12, 28), date(2026, 1, 2), 0, landing
    )

    assert len(first) == 2
    assert first[0].parent == landing / "extractions" / "2025" / "12"
    assert first[1].parent == landing / "extractions" / "2026" / "01"
    area_calls = _area_calls(calls)
    assert len(area_calls) == 2
    assert area_calls[0].endswith("/4/2025-12-28")
    assert area_calls[1].endswith("/2/2026-01-01")

    second = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 12, 28), date(2026, 1, 2), 0, landing
    )

    assert second == []
    assert len(_area_calls(calls)) == 2


def test_interrupted_month_leaves_nothing_and_next_run_retries_it(
    monkeypatch, tmp_path
):
    body = _csv(SP_COLUMNS, [SP_ROW])
    calls: list[str] = []
    responses = [
        _response(body),
        _response(f"error {SECRET}", status_code=401),
        _response(body),
        _response(body),
    ]
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(calls, responses, availability=_availability(sp_end="2025-01-08")),
    )
    landing = tmp_path / "landing"

    with pytest.raises(ApiError):
        download_detections(
            SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 8), 5, landing
        )

    assert list((landing / "extractions").rglob("*.json")) == []
    if (landing / "detections").exists():
        assert list((landing / "detections").rglob("*.json")) == []
    assert len(_area_calls(calls)) == 2

    resumed = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 8), 5, landing
    )

    assert len(resumed) == 1
    assert resumed[0].parent == landing / "extractions" / "2025" / "01"
    resumed_record = json.loads(resumed[0].read_text(encoding="utf-8"))
    assert resumed_record["start_date"] == "2025-01-01"
    assert resumed_record["end_date"] == "2025-01-08"
    assert resumed_record["row_count"] == 2
    assert _area_calls(calls)[-1].endswith("/3/2025-01-06")
    assert len(_area_calls(calls)) == 4


def test_last_five_days_are_reloaded_into_new_files(monkeypatch, tmp_path):
    body = _csv(SP_COLUMNS, [SP_ROW])
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(calls, [_response(body)] * 3, availability=_availability()),
    )
    landing = tmp_path / "landing"

    first = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 10), 5, landing
    )

    assert len(first) == 1
    first_record = json.loads(first[0].read_text(encoding="utf-8"))
    assert first_record["start_date"] == "2025-01-01"
    assert first_record["end_date"] == "2025-01-10"
    assert first_record["row_count"] == 2
    first_data = Path(first_record["file"])
    assert len(first_data.read_text(encoding="utf-8").splitlines()) == 2
    old_extractions = sorted((landing / "extractions").rglob("*.json"))
    old_detections = sorted((landing / "detections").rglob("*.json"))
    old_contents = {
        path: path.read_text(encoding="utf-8")
        for path in old_extractions + old_detections
    }
    assert len(old_contents) == 2
    assert len(_area_calls(calls)) == 2

    second = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 10), 5, landing
    )

    assert len(second) == 1
    assert len(_area_calls(calls)) == 3
    assert _area_calls(calls)[-1].endswith("/5/2025-01-06")
    assert second[0] not in old_extractions
    new_record = json.loads(second[0].read_text(encoding="utf-8"))
    assert new_record["start_date"] == "2025-01-06"
    assert new_record["end_date"] == "2025-01-10"
    assert Path(new_record["file"]) not in old_detections
    for path, content in old_contents.items():
        assert path.exists()
        assert path.read_text(encoding="utf-8") == content
    assert len(list((landing / "extractions").rglob("*.json"))) == 2
    assert len(list((landing / "detections").rglob("*.json"))) == 2


def test_end_is_capped_at_last_nrt_day(monkeypatch, tmp_path):
    body = _csv(SP_COLUMNS, [])
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [_response(body), _response(body)],
            availability=_availability(
                sp_end="2025-01-10", nrt_end="2025-01-07"
            ),
        ),
    )
    landing = tmp_path / "landing"

    paths = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 10), 0, landing
    )

    assert len(paths) == 1
    area_calls = _area_calls(calls)
    assert area_calls[0].endswith("/5/2025-01-01")
    assert area_calls[1].endswith("/2/2025-01-06")
    record = json.loads(paths[0].read_text(encoding="utf-8"))
    assert record["start_date"] == "2025-01-01"
    assert record["end_date"] == "2025-01-07"
    assert record["row_count"] == 0


@pytest.mark.parametrize("case", ["http_error", "header", "short_row"])
def test_bad_response_writes_nothing(monkeypatch, tmp_path, case):
    if case == "http_error":
        area = _response(f"error {SECRET}", status_code=401)
    elif case == "header":
        area = _response(f"latitude,{SECRET}\n-33,-70\n")
    else:
        area = _response(
            ",".join(SP_COLUMNS) + "\n" + ",".join(SP_ROW[:5]) + "\n"
        )
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(calls, [area], availability=_availability()),
    )
    landing = tmp_path / "landing"

    with pytest.raises(ApiError) as exc_info:
        download_detections(
            SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 2), 0, landing
        )

    assert SECRET not in str(exc_info.value)
    assert "latitude" not in str(exc_info.value)
    assert not (landing / "detections").exists()
    assert not (landing / "extractions").exists()
    if landing.exists():
        assert list(landing.rglob("*.json")) == []


def test_secret_never_leaks_to_files_logs_output_or_traceback(
    monkeypatch, tmp_path, caplog, capsys
):
    body = _csv(SP_COLUMNS, [SP_ROW])
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(calls, [_response(body)], availability=_availability()),
    )
    landing = tmp_path / "landing"

    paths = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 2), 0, landing
    )

    for path in landing.rglob("*"):
        assert SECRET not in str(path)
        if path.is_file():
            assert SECRET not in path.read_text(encoding="utf-8")
    assert SECRET not in repr(paths)
    assert SECRET not in caplog.text
    captured = capsys.readouterr()
    assert SECRET not in captured.out
    assert SECRET not in captured.err

    def raise_with_url(url, **kwargs):
        if "/data_availability/" in url:
            return _response(_availability())
        raise requests.ConnectionError(f"Max retries exceeded with url: {url}")

    monkeypatch.setattr(requests, "get", raise_with_url)
    failed_landing = tmp_path / "failed"
    with pytest.raises(ApiError) as exc_info:
        download_detections(
            SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 2), 0, failed_landing
        )
    error_text = "".join(
        traceback.format_exception(
            type(exc_info.value), exc_info.value, exc_info.value.__traceback__
        )
    )
    assert SECRET not in error_text
    assert SECRET not in str(exc_info.value)
    assert SECRET not in repr(exc_info.value)
    assert SECRET not in caplog.text
    captured = capsys.readouterr()
    assert SECRET not in captured.out
    assert SECRET not in captured.err
    if failed_landing.exists():
        assert list(failed_landing.rglob("*.json")) == []


def test_complete_year_uses_annual_file_with_raw_text_values(monkeypatch, tmp_path):
    year = 2025
    row2 = [
        "-33.45", "-70.67", "301.20", "1.1", "1.0", "2025-01-02",
        "0600", "N20", "VIIRS", "n", "2.0", "281.00", "10.0", "N", "2",
    ]
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [],
            availability=_full_year_availability(year),
            annual_responses=[
                _response(_csv(SP_COLUMNS, [ANNUAL_ROW, row2])),
            ],
        ),
    )
    landing = tmp_path / "landing"

    paths = download_detections(
        SECRET, BBOX, COUNTRY, date(year, 1, 1), date(year, 12, 31), 0, landing
    )

    assert len(paths) == 1
    assert _area_calls(calls) == []
    annual_calls = _annual_call_urls(calls)
    assert annual_calls == [_annual_url(year)]
    assert SECRET not in annual_calls[0]

    record_path = paths[0]
    assert record_path.parent == landing / "extractions" / str(year) / "01"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    assert record["source"] == "firms"
    assert record["product"] == PRODUCT_SP
    assert record["start_date"] == f"{year}-01-01"
    assert record["end_date"] == f"{year}-12-31"
    assert record["row_count"] == 2

    data_path = Path(record["file"])
    assert data_path.parent == landing / "detections" / str(year) / "01"
    rows = [
        json.loads(line)
        for line in data_path.read_text(encoding="utf-8").splitlines()
    ]
    assert rows == [
        dict(zip(SP_COLUMNS, ANNUAL_ROW)),
        dict(zip(SP_COLUMNS, row2)),
    ]
    assert all(isinstance(value, str) for value in rows[0].values())
    assert rows[0]["acq_time"] == "0531"
    assert rows[0]["satellite"] == "N20"


def test_annual_year_still_reloads_last_days_from_api(monkeypatch, tmp_path):
    year = 2025
    body = _csv(SP_COLUMNS, [SP_ROW])
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [_response(body)],
            availability=_full_year_availability(year),
            annual_responses=[_response(_csv(SP_COLUMNS, [ANNUAL_ROW]))],
        ),
    )
    landing = tmp_path / "landing"

    paths = download_detections(
        SECRET, BBOX, COUNTRY, date(year, 1, 1), date(year, 12, 31), 5, landing
    )

    assert len(paths) == 2
    annual = json.loads(paths[0].read_text(encoding="utf-8"))
    assert annual["start_date"] == f"{year}-01-01"
    assert annual["end_date"] == f"{year}-12-31"
    reloaded = json.loads(paths[1].read_text(encoding="utf-8"))
    assert reloaded["product"] == PRODUCT_SP
    assert reloaded["start_date"] == "2025-12-27"
    assert reloaded["end_date"] == "2025-12-31"
    assert reloaded["row_count"] == 1
    area_calls = _area_calls(calls)
    assert len(area_calls) == 1
    assert area_calls[0].endswith("/5/2025-12-27")


def test_annual_404_falls_back_to_api_days(monkeypatch, tmp_path):
    year = 2025
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [_empty_area] * 100,
            availability=_full_year_availability(year),
            annual_responses=[_response("not found", status_code=404)],
        ),
    )
    landing = tmp_path / "landing"

    paths = download_detections(
        SECRET, BBOX, COUNTRY, date(year, 1, 1), date(year, 12, 31), 0, landing
    )

    assert len(_annual_call_urls(calls)) == 1
    assert len(_area_calls(calls)) > 0
    assert len(paths) == 12
    for path in paths:
        record = json.loads(path.read_text(encoding="utf-8"))
        start = date.fromisoformat(record["start_date"])
        end = date.fromisoformat(record["end_date"])
        assert (start.year, start.month) == (end.year, end.month)
        assert not (start.month == 1 and end.month == 12)
        assert record["row_count"] == 0
        assert record["file"] is None
        assert path.parent == (
            landing / "extractions" / f"{start.year:04d}" / f"{start.month:02d}"
        )


@pytest.mark.parametrize(
    "case",
    ["http_error", "header", "empty", "out_of_year", "invalid_date", "short_row"],
)
def test_bad_annual_file_writes_nothing(monkeypatch, tmp_path, case):
    year = 2025
    bad_row = list(ANNUAL_ROW)
    if case == "http_error":
        annual = _response(f"error {SECRET}", status_code=401)
    elif case == "header":
        annual = _response(f"latitude,{SECRET}\n-33,-70\n")
    elif case == "empty":
        annual = _response(_csv(SP_COLUMNS, []))
    elif case == "out_of_year":
        bad_row[5] = "2024-12-31"
        annual = _response(_csv(SP_COLUMNS, [bad_row]))
    elif case == "invalid_date":
        bad_row[5] = "not-a-date"
        annual = _response(_csv(SP_COLUMNS, [bad_row]))
    else:
        annual = _response(
            ",".join(SP_COLUMNS) + "\n" + ",".join(ANNUAL_ROW[:5]) + "\n"
        )
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [],
            availability=_full_year_availability(year),
            annual_responses=[annual],
        ),
    )
    landing = tmp_path / "landing"

    with pytest.raises(ApiError) as exc_info:
        download_detections(
            SECRET, BBOX, COUNTRY, date(year, 1, 1), date(year, 12, 31), 0, landing
        )

    message = str(exc_info.value)
    assert str(year) in message
    assert "anual" in message.lower()
    assert SECRET not in message
    assert _area_calls(calls) == []
    assert not (landing / "detections").exists()
    assert not (landing / "extractions").exists()
    if landing.exists():
        assert list(landing.rglob("*.json")) == []


@pytest.mark.parametrize("loaded_product", [PRODUCT_SP, PRODUCT_NRT])
def test_year_with_any_loaded_day_uses_api(monkeypatch, tmp_path, loaded_product):
    year = 2025
    landing = tmp_path / "landing"
    _seed_record(landing, loaded_product, f"{year}-01-01", f"{year}-01-01")
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [_empty_area] * 100,
            availability=_full_year_availability(year),
        ),
    )

    paths = download_detections(
        SECRET, BBOX, COUNTRY, date(year, 1, 1), date(year, 12, 31), 0, landing
    )

    assert _annual_call_urls(calls) == []
    assert len(_area_calls(calls)) > 0
    assert len(paths) == 12


def test_year_not_covered_by_sp_uses_api(monkeypatch, tmp_path):
    year = 2025
    calls: list[str] = []
    availability = _availability(
        sp_start=f"{year}-01-01",
        sp_end=f"{year}-06-30",
        nrt_start=f"{year}-01-01",
        nrt_end=f"{year}-12-31",
    )
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(calls, [_empty_area] * 100, availability=availability),
    )
    landing = tmp_path / "landing"

    paths = download_detections(
        SECRET, BBOX, COUNTRY, date(year, 1, 1), date(year, 12, 31), 0, landing
    )

    assert _annual_call_urls(calls) == []
    assert len(_area_calls(calls)) > 0
    records = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    assert len(records) == 12
    assert {record["product"] for record in records} == {PRODUCT_SP, PRODUCT_NRT}


def test_second_run_does_not_repeat_annual_file(monkeypatch, tmp_path):
    year = 2025
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [],
            availability=_full_year_availability(year),
            annual_responses=[
                _response(_csv(SP_COLUMNS, [ANNUAL_ROW])),
                _response(_csv(SP_COLUMNS, [ANNUAL_ROW])),
            ],
        ),
    )
    landing = tmp_path / "landing"

    first = download_detections(
        SECRET, BBOX, COUNTRY, date(year, 1, 1), date(year, 12, 31), 0, landing
    )
    second = download_detections(
        SECRET, BBOX, COUNTRY, date(year, 1, 1), date(year, 12, 31), 0, landing
    )

    assert len(first) == 1
    assert second == []
    assert len(_annual_call_urls(calls)) == 1
    assert _area_calls(calls) == []


def test_month_change_creates_one_extraction_per_month(monkeypatch, tmp_path):
    body = _csv(SP_COLUMNS, [SP_ROW])
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [_response(body), _response(body)],
            availability=_availability(
                sp_start="2025-01-01",
                sp_end="2025-02-10",
                nrt_start="2025-01-01",
                nrt_end="2025-02-10",
            ),
        ),
    )
    landing = tmp_path / "landing"

    paths = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 1, 30), date(2025, 2, 2), 0, landing
    )

    assert len(paths) == 2
    assert paths[0].parent == landing / "extractions" / "2025" / "01"
    assert paths[1].parent == landing / "extractions" / "2025" / "02"
    january = json.loads(paths[0].read_text(encoding="utf-8"))
    february = json.loads(paths[1].read_text(encoding="utf-8"))
    assert (january["start_date"], january["end_date"]) == ("2025-01-30", "2025-01-31")
    assert (february["start_date"], february["end_date"]) == ("2025-02-01", "2025-02-02")
    area_calls = _area_calls(calls)
    assert len(area_calls) == 2
    assert area_calls[0].endswith("/2/2025-01-30")
    assert area_calls[1].endswith("/2/2025-02-01")


def test_month_longer_than_five_days_is_one_extraction_with_summed_rows(
    monkeypatch, tmp_path
):
    body = _csv(SP_COLUMNS, [SP_ROW])
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [_response(body)] * 3,
            availability=_availability(
                sp_start="2025-01-01", sp_end="2025-01-12",
                nrt_start="2025-01-01", nrt_end="2025-01-12",
            ),
        ),
    )
    landing = tmp_path / "landing"

    paths = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 12), 0, landing
    )

    assert len(paths) == 1
    record = json.loads(paths[0].read_text(encoding="utf-8"))
    assert record["start_date"] == "2025-01-01"
    assert record["end_date"] == "2025-01-12"
    assert record["row_count"] == 3
    data_lines = Path(record["file"]).read_text(encoding="utf-8").splitlines()
    assert len(data_lines) == 3
    area_calls = _area_calls(calls)
    assert [url.rsplit("/", 2)[1:] for url in area_calls] == [
        ["5", "2025-01-01"],
        ["5", "2025-01-06"],
        ["2", "2025-01-11"],
    ]


def test_product_change_within_month_creates_separate_extractions(
    monkeypatch, tmp_path
):
    sp_body = _csv(SP_COLUMNS, [SP_ROW])
    nrt_body = _csv(NRT_COLUMNS, [NRT_ROW])
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [_response(sp_body), _response(nrt_body)],
            availability=_availability(
                sp_start="2025-01-01", sp_end="2025-01-03",
                nrt_start="2025-01-01", nrt_end="2025-01-08",
            ),
        ),
    )
    landing = tmp_path / "landing"

    paths = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 8), 0, landing
    )

    assert len(paths) == 2
    assert paths[0].parent == landing / "extractions" / "2025" / "01"
    assert paths[1].parent == landing / "extractions" / "2025" / "01"
    sp_record = json.loads(paths[0].read_text(encoding="utf-8"))
    nrt_record = json.loads(paths[1].read_text(encoding="utf-8"))
    assert sp_record["product"] == PRODUCT_SP
    assert (sp_record["start_date"], sp_record["end_date"]) == (
        "2025-01-01", "2025-01-03",
    )
    assert nrt_record["product"] == PRODUCT_NRT
    assert (nrt_record["start_date"], nrt_record["end_date"]) == (
        "2025-01-04", "2025-01-08",
    )
    nrt_rows = [
        json.loads(line)
        for line in Path(nrt_record["file"]).read_text(encoding="utf-8").splitlines()
    ]
    assert nrt_rows[0]["type"] is None
    area_calls = _area_calls(calls)
    assert len(area_calls) == 2
    assert f"/{PRODUCT_SP}/" in area_calls[0]
    assert area_calls[0].endswith("/3/2025-01-01")
    assert f"/{PRODUCT_NRT}/" in area_calls[1]
    assert area_calls[1].endswith("/5/2025-01-04")


def test_non_contiguous_days_in_same_month_are_separate_extractions(
    monkeypatch, tmp_path
):
    landing = tmp_path / "landing"
    _seed_record(landing, PRODUCT_SP, "2025-01-02", "2025-01-04")
    body = _csv(SP_COLUMNS, [SP_ROW])
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [_response(body), _response(body)],
            availability=_availability(),
        ),
    )

    paths = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 1, 5), 0, landing
    )

    assert len(paths) == 2
    records = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    assert [(r["start_date"], r["end_date"]) for r in records] == [
        ("2025-01-01", "2025-01-01"),
        ("2025-01-05", "2025-01-05"),
    ]
    assert all(path.parent == landing / "extractions" / "2025" / "01" for path in paths)
    area_calls = _area_calls(calls)
    assert len(area_calls) == 2
    assert area_calls[0].endswith("/1/2025-01-01")
    assert area_calls[1].endswith("/1/2025-01-05")


def test_failure_mid_month_keeps_previous_month_and_drops_failed_month(
    monkeypatch, tmp_path
):
    body = _csv(SP_COLUMNS, [SP_ROW])
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [
                _response(body),
                _response(body),
                _response(f"error {SECRET}", status_code=401),
            ],
            availability=_availability(
                sp_start="2025-01-01", sp_end="2025-02-10",
                nrt_start="2025-01-01", nrt_end="2025-02-10",
            ),
        ),
    )
    landing = tmp_path / "landing"

    with pytest.raises(ApiError):
        download_detections(
            SECRET, BBOX, COUNTRY, date(2025, 1, 30), date(2025, 2, 6), 0, landing
        )

    records = sorted((landing / "extractions").rglob("*.json"))
    assert len(records) == 1
    assert records[0].parent == landing / "extractions" / "2025" / "01"
    record = json.loads(records[0].read_text(encoding="utf-8"))
    assert (record["start_date"], record["end_date"]) == ("2025-01-30", "2025-01-31")
    assert record["row_count"] == 1
    data_path = Path(record["file"])
    assert data_path.exists()
    assert data_path.parent == landing / "detections" / "2025" / "01"
    assert not (landing / "extractions" / "2025" / "02").exists()
    assert not (landing / "detections" / "2025" / "02").exists()
    area_calls = _area_calls(calls)
    assert len(area_calls) == 3
    assert area_calls[-1].endswith("/1/2025-02-06")


def test_reload_crossing_month_writes_two_files(monkeypatch, tmp_path):
    landing = tmp_path / "landing"
    old_record = _seed_record(
        landing,
        PRODUCT_SP,
        "2025-01-01",
        "2025-02-02",
        extracted_at="2025-02-05T12:00:00+00:00",
    )
    old_text = old_record.read_text(encoding="utf-8")
    body = _csv(SP_COLUMNS, [SP_ROW])
    calls: list[str] = []
    monkeypatch.setattr(
        requests,
        "get",
        _fake_get(
            calls,
            [_response(body), _response(body)],
            availability=_availability(
                sp_start="2025-01-01", sp_end="2025-02-10",
                nrt_start="2025-01-01", nrt_end="2025-02-10",
            ),
        ),
    )

    paths = download_detections(
        SECRET, BBOX, COUNTRY, date(2025, 1, 1), date(2025, 2, 2), 5, landing
    )

    assert len(paths) == 2
    assert paths[0].parent == landing / "extractions" / "2025" / "01"
    assert paths[1].parent == landing / "extractions" / "2025" / "02"
    january = json.loads(paths[0].read_text(encoding="utf-8"))
    february = json.loads(paths[1].read_text(encoding="utf-8"))
    assert (january["start_date"], january["end_date"]) == (
        "2025-01-29", "2025-01-31",
    )
    assert (february["start_date"], february["end_date"]) == (
        "2025-02-01", "2025-02-02",
    )
    area_calls = _area_calls(calls)
    assert len(area_calls) == 2
    assert area_calls[0].endswith("/3/2025-01-29")
    assert area_calls[1].endswith("/2/2025-02-01")
    assert old_record.read_text(encoding="utf-8") == old_text
