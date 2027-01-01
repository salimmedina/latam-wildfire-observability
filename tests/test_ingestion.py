"""Pruebas de ingestión FIRMS y constructores de bronze."""
from datetime import date, datetime
from types import SimpleNamespace

import pandas as pd
import pytest

from src.bronze.load_bronze import (
    DETECTION_COLUMNS,
    LOG_COLUMNS,
    detection_rows,
    log_rows,
)
from src.ingestion.nasa_firms_api import (
    NRT_COLUMNS,
    PRODUCT_NRT,
    PRODUCT_SP,
    SP_COLUMNS,
    ApiError,
    fetch_availability,
    fetch_detections,
    plan_requests,
)
from src.utils import api_client

SECRET = "SECRET_FIRMS_KEY_123"
BBOX = [-76.0, -56.0, -66.0, -17.0]


def _response(text: str, status_code: int = 200):
    return SimpleNamespace(text=text, status_code=status_code)


def _source_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            [
                "-33.44", "-70.66", "300.1", "1.2", "1.0", "2025-01-01",
                "256", "NOAA-20", "VIIRS", "h", "2.0", "280.5", "12.5",
                "D", "1",
            ],
            [
                "-33.45", "-70.67", "301.2", "1.1", "1.0", "2025-01-01",
                "5", "NOAA-20", "VIIRS", "n", "2.0", "281.0", "10.0",
                "N", "2",
            ],
            [
                "-20.10", "-70.20", "310.0", "1.0", "1.0", "2025-01-03",
                "2359", "NOAA-20", "VIIRS", "l", "2.0", "290.0", "5.0",
                "D", "1",
            ],
        ],
        columns=SP_COLUMNS,
    )


def test_fetch_availability_returns_ranges(monkeypatch):
    seen = {}

    def fake_get(url, *, label, **kwargs):
        seen["url"] = url
        seen["label"] = label
        return _response(
            "data_id,min_date,max_date\n"
            "VIIRS_NOAA20_SP,2018-01-02,2026-01-01\n"
            "VIIRS_NOAA20_NRT,2019-02-03 00:00:00,2026-01-02\n"
        )

    monkeypatch.setattr(api_client, "get", fake_get)
    result = fetch_availability("KEY")

    assert result == {
        PRODUCT_SP: (date(2018, 1, 2), date(2026, 1, 1)),
        PRODUCT_NRT: (date(2019, 2, 3), date(2026, 1, 2)),
    }
    assert seen["url"].endswith("/data_availability/csv/KEY/ALL")
    assert "KEY" not in seen["label"]


@pytest.mark.parametrize(
    "body",
    ["Invalid MAP_KEY SECRET_FIRMS_KEY_123", "", "data_id,other\nX,1\n"],
)
def test_fetch_availability_rejects_error_body_without_key(
    monkeypatch, caplog, body
):
    monkeypatch.setattr(
        api_client, "get", lambda *a, **k: _response(body)
    )
    with pytest.raises(ApiError) as exc_info:
        fetch_availability(SECRET)
    assert SECRET not in str(exc_info.value)
    assert SECRET not in repr(exc_info.value)
    assert SECRET not in caplog.text


def test_fetch_detections_sp_returns_string_columns(monkeypatch):
    seen = {}
    body = ",".join(SP_COLUMNS) + "\n" + ",".join(_source_df().iloc[0]) + "\n"

    def fake_get(url, *, label, **kwargs):
        seen["url"] = url
        return _response(body)

    monkeypatch.setattr(api_client, "get", fake_get)
    df = fetch_detections(
        SECRET, PRODUCT_SP, BBOX, date(2025, 1, 1), date(2025, 1, 5)
    )

    assert list(df.columns) == SP_COLUMNS
    assert len(df) == 1
    assert df.loc[0, "type"] == "1"
    assert df.loc[0, "latitude"] == "-33.44"
    assert all(isinstance(value, str) for value in df.iloc[0].tolist())
    expected_path = f"/area/csv/{SECRET}/{PRODUCT_SP}/-76.0,-56.0,-66.0,-17.0/5/2025-01-01"
    assert seen["url"].endswith(expected_path)


def test_fetch_detections_nrt_adds_type_none(monkeypatch):
    rows = [
        ",".join(_source_df().iloc[0].tolist()[:-1]),
        ",".join(_source_df().iloc[1].tolist()[:-1]),
    ]
    body = ",".join(NRT_COLUMNS) + "\n" + "\n".join(rows) + "\n"
    monkeypatch.setattr(api_client, "get", lambda *a, **k: _response(body))
    df = fetch_detections(
        SECRET, PRODUCT_NRT, BBOX, date(2025, 1, 1), date(2025, 1, 1)
    )

    assert list(df.columns) == SP_COLUMNS
    assert df["type"].tolist() == [None, None]
    assert df.loc[0, "acq_time"] == "256"
    for column in NRT_COLUMNS:
        assert all(isinstance(value, str) for value in df[column].tolist())


@pytest.mark.parametrize("product,columns", [
    (PRODUCT_SP, SP_COLUMNS),
    (PRODUCT_NRT, NRT_COLUMNS),
])
def test_fetch_detections_empty_frame_keeps_columns(
    monkeypatch, product, columns
):
    monkeypatch.setattr(
        api_client, "get",
        lambda *a, **k: _response(",".join(columns) + "\n"),
    )
    df = fetch_detections(
        SECRET, product, BBOX, date(2025, 1, 1), date(2025, 1, 1)
    )

    assert df.empty
    assert list(df.columns) == SP_COLUMNS


@pytest.mark.parametrize("function", ["availability", "detections"])
def test_api_error_body_never_leaks_key(monkeypatch, caplog, function):
    body = f"Invalid MAP_KEY {SECRET}"
    monkeypatch.setattr(
        api_client, "get", lambda *a, **k: _response(body)
    )
    with pytest.raises(ApiError) as exc_info:
        if function == "availability":
            fetch_availability(SECRET)
        else:
            fetch_detections(
                SECRET, PRODUCT_SP, BBOX, date(2025, 1, 1), date(2025, 1, 1)
            )
    assert SECRET not in str(exc_info.value)
    assert SECRET not in repr(exc_info.value)
    assert SECRET not in caplog.text


def test_http_failure_never_leaks_key(monkeypatch):
    monkeypatch.setattr(
        api_client.requests,
        "get",
        lambda *a, **k: _response(f"error {SECRET}", status_code=401),
    )
    with pytest.raises(ApiError) as exc_info:
        fetch_detections(
            SECRET, PRODUCT_SP, BBOX, date(2025, 1, 1), date(2025, 1, 1)
        )
    assert SECRET not in str(exc_info.value)
    assert SECRET not in repr(exc_info.value)


def test_plan_requests_prefers_sp_and_splits_boundary_and_chunks():
    availability = {
        PRODUCT_SP: (date(2025, 1, 1), date(2025, 1, 3)),
        PRODUCT_NRT: (date(2025, 1, 1), date(2025, 1, 12)),
    }

    assert plan_requests(date(2025, 1, 1), date(2025, 1, 8), availability) == [
        (PRODUCT_SP, date(2025, 1, 1), date(2025, 1, 3)),
        (PRODUCT_NRT, date(2025, 1, 4), date(2025, 1, 8)),
    ]
    assert plan_requests(date(2025, 1, 1), date(2025, 1, 12), availability) == [
        (PRODUCT_SP, date(2025, 1, 1), date(2025, 1, 3)),
        (PRODUCT_NRT, date(2025, 1, 4), date(2025, 1, 8)),
        (PRODUCT_NRT, date(2025, 1, 9), date(2025, 1, 12)),
    ]


def test_plan_requests_only_nrt_chunks_by_five():
    availability = {
        PRODUCT_NRT: (date(2025, 2, 1), date(2025, 2, 12)),
    }
    assert plan_requests(date(2025, 2, 1), date(2025, 2, 12), availability) == [
        (PRODUCT_NRT, date(2025, 2, 1), date(2025, 2, 5)),
        (PRODUCT_NRT, date(2025, 2, 6), date(2025, 2, 10)),
        (PRODUCT_NRT, date(2025, 2, 11), date(2025, 2, 12)),
    ]


def test_plan_requests_raises_if_day_not_covered():
    availability = {
        PRODUCT_SP: (date(2025, 1, 1), date(2025, 1, 2)),
        PRODUCT_NRT: (date(2025, 1, 4), date(2025, 1, 5)),
    }
    with pytest.raises(ValueError):
        plan_requests(date(2025, 1, 1), date(2025, 1, 5), availability)


def test_detection_rows_adds_bronze_metadata():
    source = _source_df()
    ingested_at = datetime(2025, 1, 4, 5, 6, 7)
    bronze = detection_rows(source, PRODUCT_SP, "batch-1", ingested_at)

    assert list(bronze.columns) == DETECTION_COLUMNS
    assert len(bronze) == 3
    assert bronze["product"].tolist() == [PRODUCT_SP] * 3
    assert bronze["batch_id"].tolist() == ["batch-1"] * 3
    assert bronze["ingested_at"].tolist() == [pd.Timestamp(ingested_at)] * 3
    assert bronze.loc[0, "acq_time"] == "256"
    assert bronze.loc[0, "type"] == "1"
    assert "product" not in source.columns


def test_detection_rows_nrt_without_type_and_empty():
    source = _source_df().drop(columns=["type"])
    bronze = detection_rows(
        source, PRODUCT_NRT, "batch-2", datetime(2025, 1, 4)
    )
    assert list(bronze.columns) == DETECTION_COLUMNS
    assert bronze["type"].tolist() == [None, None, None]

    empty = detection_rows(
        source.iloc[0:0], PRODUCT_NRT, "batch-3", datetime(2025, 1, 4)
    )
    assert empty.empty
    assert list(empty.columns) == DETECTION_COLUMNS
    assert pd.api.types.is_datetime64_any_dtype(empty["ingested_at"])


def test_log_rows_counts_every_requested_day_including_zero():
    source = _source_df()
    ingested_at = datetime(2025, 1, 4, 5, 6, 7)
    log = log_rows(
        source, PRODUCT_SP, date(2025, 1, 1), date(2025, 1, 4),
        "batch-1", ingested_at,
    )

    assert list(log.columns) == LOG_COLUMNS
    assert log["acq_date"].tolist() == [
        date(2025, 1, 1), date(2025, 1, 2), date(2025, 1, 3), date(2025, 1, 4)
    ]
    assert log["row_count"].tolist() == [2, 0, 1, 0]
    assert log["product"].tolist() == [PRODUCT_SP] * 4
    assert log["batch_id"].tolist() == ["batch-1"] * 4
    assert log["ingested_at"].tolist() == [pd.Timestamp(ingested_at)] * 4
    assert log["row_count"].dtype == "int64"


def test_log_rows_empty_day():
    source = _source_df().iloc[0:0]
    log = log_rows(
        source, PRODUCT_NRT, date(2025, 1, 10), date(2025, 1, 10),
        "batch-9", datetime(2025, 1, 11),
    )
    assert len(log) == 1
    assert log.loc[0, "acq_date"] == date(2025, 1, 10)
    assert log.loc[0, "row_count"] == 0
    assert log.loc[0, "product"] == PRODUCT_NRT
