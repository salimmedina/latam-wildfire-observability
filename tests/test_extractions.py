"""Pruebas de las carpetas por año y mes en landing."""
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from src.ingestion.extractions import loaded_days, save_extraction


def _write_record(landing: Path, folder: str, name: str, record: dict) -> Path:
    path = landing / "extractions" / folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    return path


def test_save_extraction_writes_data_and_record_under_start_year_and_month(tmp_path):
    landing = tmp_path / "landing"

    record_path = save_extraction(
        landing,
        "detections",
        "firms",
        "VIIRS_NOAA20_SP",
        date(2025, 3, 15),
        date(2025, 3, 20),
        [{"latitude": "-33.44"}],
    )

    assert record_path == landing / "extractions" / "2025" / "03" / record_path.name
    record = json.loads(record_path.read_text(encoding="utf-8"))
    assert record["start_date"] == "2025-03-15"
    assert record["end_date"] == "2025-03-20"
    data_path = Path(record["file"])
    assert data_path == landing / "detections" / "2025" / "03" / record_path.name
    assert data_path.exists()


@pytest.mark.parametrize(
    ("start", "end", "year", "month"),
    [
        (date(2025, 1, 30), date(2025, 2, 3), "2025", "01"),
        (date(2026, 12, 28), date(2027, 1, 2), "2026", "12"),
    ],
)
def test_save_extraction_keeps_crossing_range_in_start_month(
    tmp_path, start, end, year, month
):
    landing = tmp_path / "landing"

    record_path = save_extraction(
        landing, "weather", "open_meteo", "era5", start, end, [{"point_id": "P1"}]
    )

    assert record_path.parent == landing / "extractions" / year / month
    record = json.loads(record_path.read_text(encoding="utf-8"))
    assert record["start_date"] == start.isoformat()
    assert record["end_date"] == end.isoformat()
    data_path = Path(record["file"])
    assert data_path.parent == landing / "weather" / year / month
    assert data_path.name == record_path.name


def test_loaded_days_reads_records_from_several_month_folders(tmp_path):
    landing = tmp_path / "landing"
    ranges = [
        ("2025/01", date(2025, 1, 30), date(2025, 2, 2)),
        ("2025/02", date(2025, 2, 3), date(2025, 2, 4)),
        ("2026/12", date(2026, 12, 30), date(2027, 1, 2)),
    ]
    for index, (folder, start, end) in enumerate(ranges):
        _write_record(
            landing,
            folder,
            f"record_{index}.json",
            {
                "source": "firms",
                "product": "VIIRS_NOAA20_SP",
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "row_count": 1,
                "file": None,
                "extracted_at": "2027-01-10T12:00:00+00:00",
            },
        )

    expected = set()
    for _, start, end in ranges:
        for offset in range((end - start).days + 1):
            expected.add((start + timedelta(days=offset), "VIIRS_NOAA20_SP"))

    assert loaded_days(landing, "firms", 1) == expected


def test_loaded_days_ignores_temporary_files_inside_month_folder(tmp_path):
    landing = tmp_path / "landing"
    folder = landing / "extractions" / "2025" / "01"
    folder.mkdir(parents=True)
    (folder / "_VIIRS_NOAA20_SP_2025-01-01_2025-01-05.json.tmp").write_text(
        '{"source": "firms", "product": "VIIRS_NOAA20_SP", "start_date": "2025-01-01"',
        encoding="utf-8",
    )

    assert loaded_days(landing, "firms", 1) == set()
