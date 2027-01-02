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
BBOX = [-76.0, -56.0, -66.0, -17.0]
SP_ROW = [
    "-33.44", "-70.66", "300.10", "1.2", "1.0", "2025-01-01",
    "256", "NOAA-20", "VIIRS", "h", "2.0", "280.50", "12.5", "D", "1",
]
NRT_ROW = SP_ROW[:-1]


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


def _fake_get(calls: list[str], area_responses: list, availability: str | None = None):
    responses = iter(area_responses)

    def fake_get(url, **kwargs):
        calls.append(url)
        if "/data_availability/" in url:
            return _response(availability or _availability())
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
        SECRET, BBOX, date(2025, 1, 1), date(2025, 1, 2), 0, landing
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
        SECRET, BBOX, date(2025, 1, 1), date(2025, 1, 2), 0, landing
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
        SECRET, BBOX, date(2025, 1, 1), date(2025, 1, 5), 0, landing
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
        SECRET, BBOX, date(2025, 1, 1), date(2025, 1, 5), 0, landing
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
        SECRET, BBOX, date(2025, 1, 1), date(2025, 1, 5), 0, landing
    )

    assert len(first) == 1
    assert first[0].parent == landing / "extractions" / "2025" / "01"
    record = json.loads(first[0].read_text(encoding="utf-8"))
    assert record["row_count"] == 0
    assert record["file"] is None
    assert not (landing / "detections").exists()
    assert len(_area_calls(calls)) == 1

    second = download_detections(
        SECRET, BBOX, date(2025, 1, 1), date(2025, 1, 5), 0, landing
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
        SECRET, BBOX, date(2025, 12, 28), date(2026, 1, 2), 0, landing
    )

    assert len(first) == 2
    assert first[0].parent == landing / "extractions" / "2025" / "12"
    assert first[1].parent == landing / "extractions" / "2026" / "01"
    assert len(_area_calls(calls)) == 2

    second = download_detections(
        SECRET, BBOX, date(2025, 12, 28), date(2026, 1, 2), 0, landing
    )

    assert second == []
    assert len(_area_calls(calls)) == 2


def test_interrupted_run_resumes_with_missing_days_and_reload(monkeypatch, tmp_path):
    body = _csv(SP_COLUMNS, [SP_ROW])
    calls: list[str] = []
    responses = [
        _response(body),
        _response(f"error {SECRET}", status_code=401),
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
            SECRET, BBOX, date(2025, 1, 1), date(2025, 1, 8), 5, landing
        )

    first_records = sorted((landing / "extractions").rglob("*.json"))
    assert len(first_records) == 1
    assert first_records[0].parent == landing / "extractions" / "2025" / "01"
    first_record = json.loads(first_records[0].read_text(encoding="utf-8"))
    assert first_record["start_date"] == "2025-01-01"
    assert first_record["end_date"] == "2025-01-05"
    assert Path(first_record["file"]).exists()
    assert len(_area_calls(calls)) == 2

    resumed = download_detections(
        SECRET, BBOX, date(2025, 1, 1), date(2025, 1, 8), 5, landing
    )

    assert len(resumed) == 1
    assert resumed[0].parent == landing / "extractions" / "2025" / "01"
    resumed_record = json.loads(resumed[0].read_text(encoding="utf-8"))
    assert resumed_record["start_date"] == "2025-01-04"
    assert resumed_record["end_date"] == "2025-01-08"
    assert _area_calls(calls)[-1].endswith("/5/2025-01-04")
    assert len(_area_calls(calls)) == 3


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
        SECRET, BBOX, date(2025, 1, 1), date(2025, 1, 10), 5, landing
    )

    assert len(first) == 2
    old_extractions = sorted((landing / "extractions").rglob("*.json"))
    old_detections = sorted((landing / "detections").rglob("*.json"))
    old_contents = {
        path: path.read_text(encoding="utf-8")
        for path in old_extractions + old_detections
    }
    assert len(old_contents) == 4
    assert len(_area_calls(calls)) == 2

    second = download_detections(
        SECRET, BBOX, date(2025, 1, 1), date(2025, 1, 10), 5, landing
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
    assert len(list((landing / "extractions").rglob("*.json"))) == 3
    assert len(list((landing / "detections").rglob("*.json"))) == 3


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
        SECRET, BBOX, date(2025, 1, 1), date(2025, 1, 10), 0, landing
    )

    assert len(paths) == 2
    area_calls = _area_calls(calls)
    assert area_calls[0].endswith("/5/2025-01-01")
    assert area_calls[1].endswith("/2/2025-01-06")
    records = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    assert records[-1]["end_date"] == "2025-01-07"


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
            SECRET, BBOX, date(2025, 1, 1), date(2025, 1, 2), 0, landing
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
        SECRET, BBOX, date(2025, 1, 1), date(2025, 1, 2), 0, landing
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
            SECRET, BBOX, date(2025, 1, 1), date(2025, 1, 2), 0, failed_landing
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
