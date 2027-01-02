from datetime import date

import pytest

from src.utils.common import date_chunks, ddl_statements, load_config, sql_statements


def test_config_covers_only_chile():
    config = load_config()
    assert config["catalog"] == "latam_wildfire"
    assert config["countries"] == ["CHL"]
    assert config["firms_country"] == "Chile"
    assert config["bbox"] == [-76.0, -56.0, -66.0, -17.0]
    assert config["backfill_start"] == date(2025, 1, 1)


def test_ddl_only_creates_the_containers_and_can_be_repeated():
    statements = ddl_statements("mi_catalogo")
    targets = [s.split(" COMMENT ")[0] for s in statements]
    assert targets == [
        "CREATE CATALOG IF NOT EXISTS mi_catalogo",
        "CREATE SCHEMA IF NOT EXISTS mi_catalogo.bronze",
        "CREATE SCHEMA IF NOT EXISTS mi_catalogo.silver",
        "CREATE SCHEMA IF NOT EXISTS mi_catalogo.gold",
        "CREATE VOLUME IF NOT EXISTS mi_catalogo.bronze.landing",
    ]


def test_sql_statements_renders_load_table_template():
    statements = sql_statements(
        "sql/bronze/load_table.sql", catalog="mi_catalogo", table="divisions"
    )
    assert len(statements) == 2
    assert all("${" not in statement for statement in statements)
    assert "CREATE TABLE IF NOT EXISTS mi_catalogo.bronze.divisions" in statements[0]
    assert "COPY INTO mi_catalogo.bronze.divisions" in statements[1]
    assert "/Volumes/mi_catalogo/bronze/landing/divisions" in statements[1]


def test_load_table_reads_subfolders_with_recursive_file_lookup():
    statement = sql_statements(
        "sql/bronze/load_table.sql", catalog="mi_catalogo", table="detections"
    )[1]
    file_format = statement.index("FILEFORMAT = JSON")
    format_options = statement.index("FORMAT_OPTIONS ('recursiveFileLookup' = 'true')")
    copy_options = statement.index("COPY_OPTIONS ('mergeSchema' = 'true')")
    assert file_format < format_options < copy_options


def test_date_chunks_cover_the_range_without_overlap():
    assert date_chunks(date(2025, 1, 1), date(2025, 1, 7), 5) == [
        (date(2025, 1, 1), date(2025, 1, 5)),
        (date(2025, 1, 6), date(2025, 1, 7)),
    ]
    assert date_chunks(date(2025, 1, 2), date(2025, 1, 1), 5) == []
    with pytest.raises(ValueError):
        date_chunks(date(2025, 1, 1), date(2025, 1, 2), 0)
