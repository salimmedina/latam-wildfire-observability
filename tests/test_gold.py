"""Pruebas de la capa gold con casos calculados a mano."""
from datetime import date
import os
import time

import pytest
from pyspark.sql import SparkSession
from pyspark.sql.types import (
    BooleanType,
    DateType,
    DoubleType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
)

from src.gold.daily_summary import daily_summary
from src.gold.fire_intensity import fire_intensity
from src.gold.geographic_summary import geographic_summary
from src.gold.weather_context import weather_context
from src.gold.yearly_progress import yearly_progress


def _schema(fields):
    return StructType([StructField(name, kind, True) for name, kind in fields])


DIVISIONS_SCHEMA = _schema(
    [
        ("division_id", StringType()),
        ("country_code", StringType()),
        ("country_name", StringType()),
        ("division_name", StringType()),
        ("area_km2", DoubleType()),
    ]
)
DETECTIONS_SCHEMA = _schema(
    [
        ("division_id", StringType()),
        ("acq_date", DateType()),
        ("frp_mw", DoubleType()),
        ("daynight", StringType()),
        ("is_static_source", BooleanType()),
    ]
)
DAYS_SCHEMA = _schema(
    [
        ("summary_date", DateType()),
        ("is_provisional", BooleanType()),
    ]
)
DAILY_SCHEMA = _schema(
    [
        ("summary_date", DateType()),
        ("country_code", StringType()),
        ("country_name", StringType()),
        ("division_id", StringType()),
        ("division_name", StringType()),
        ("detections", LongType()),
        ("frp_total_mw", DoubleType()),
        ("is_provisional", BooleanType()),
    ]
)
WEATHER_SCHEMA = _schema(
    [
        ("division_id", StringType()),
        ("weather_date", DateType()),
        ("temperature_max_c", DoubleType()),
        ("precipitation_mm", DoubleType()),
        ("wind_speed_max_kmh", DoubleType()),
        ("relative_humidity_min_pct", DoubleType()),
        ("vpd_max_kpa", DoubleType()),
        ("et0_mm", DoubleType()),
    ]
)

DAILY_SUMMARY_FIELDS = [
    ("summary_date", DateType),
    ("country_code", StringType),
    ("country_name", StringType),
    ("division_id", StringType),
    ("division_name", StringType),
    ("detections", LongType),
    ("frp_total_mw", DoubleType),
    ("is_provisional", BooleanType),
]
YEARLY_PROGRESS_FIELDS = [
    ("country_code", StringType),
    ("country_name", StringType),
    ("year", IntegerType),
    ("month_day", StringType),
    ("summary_date", DateType),
    ("cumulative_detections", LongType),
    ("cumulative_frp_mw", DoubleType),
    ("base_cumulative_detections", LongType),
    ("difference", LongType),
    ("difference_pct", DoubleType),
    ("is_provisional", BooleanType),
]
FIRE_INTENSITY_FIELDS = [
    ("country_code", StringType),
    ("country_name", StringType),
    ("year", IntegerType),
    ("month", IntegerType),
    ("detections", LongType),
    ("frp_mean_mw", DoubleType),
    ("frp_median_mw", DoubleType),
    ("frp_p95_mw", DoubleType),
    ("frp_max_mw", DoubleType),
    ("night_share", DoubleType),
]
GEOGRAPHIC_SUMMARY_FIELDS = [
    ("year", IntegerType),
    ("country_code", StringType),
    ("country_name", StringType),
    ("division_id", StringType),
    ("division_name", StringType),
    ("detections", LongType),
    ("frp_total_mw", DoubleType),
    ("detections_per_1000_km2", DoubleType),
    ("rank_in_year", IntegerType),
]
WEATHER_CONTEXT_FIELDS = [
    ("country_code", StringType),
    ("country_name", StringType),
    ("division_id", StringType),
    ("division_name", StringType),
    ("year", IntegerType),
    ("month", IntegerType),
    ("detections", LongType),
    ("weather_days", LongType),
    ("temperature_max_mean_c", DoubleType),
    ("precipitation_total_mm", DoubleType),
    ("wind_speed_max_mean_kmh", DoubleType),
    ("relative_humidity_min_mean_pct", DoubleType),
    ("vpd_max_mean_kpa", DoubleType),
    ("et0_total_mm", DoubleType),
]


@pytest.fixture(scope="module")
def spark(tmp_path_factory):
    previous_tz = os.environ.get("TZ")
    os.environ["TZ"] = "UTC"
    time.tzset()
    warehouse = tmp_path_factory.mktemp("warehouse-gold")
    session = (
        SparkSession.builder.master("local[2]")
        .appName("wildfire-gold-tests")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.warehouse.dir", str(warehouse))
        .getOrCreate()
    )
    yield session
    session.stop()
    if previous_tz is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = previous_tz
    time.tzset()


def _frame(spark, rows, schema):
    return spark.createDataFrame(rows, schema=schema)


def _assert_schema(df, expected):
    assert [(field.name, type(field.dataType)) for field in df.schema.fields] == expected


def _keyed(df, *keys):
    result = {}
    for row in df.collect():
        data = row.asDict()
        result[tuple(data[key] for key in keys)] = data
    return result


def _division(division_id, country_code, country_name, division_name, area_km2=1000.0):
    return (division_id, country_code, country_name, division_name, area_km2)


def _daily(day, country_code, country_name, division_id, division_name, detections,
           frp=0.0, provisional=False):
    return (
        day,
        country_code,
        country_name,
        division_id,
        division_name,
        detections,
        frp,
        provisional,
    )


def test_daily_summary_fills_zero_days_and_excludes_static_sources(spark):
    divisions = _frame(
        spark,
        [
            _division("D1", "CHL", "Chile", "A"),
            _division("D2", "CHL", "Chile", "B"),
        ],
        DIVISIONS_SCHEMA,
    )
    days = _frame(
        spark,
        [
            (date(2025, 1, 1), False),
            (date(2025, 1, 2), True),
            (date(2025, 1, 3), True),
        ],
        DAYS_SCHEMA,
    )
    detections = _frame(
        spark,
        [
            ("D1", date(2025, 1, 1), 10.0, "N", False),
            ("D1", date(2025, 1, 1), 5.0, "D", True),
            ("D2", date(2025, 1, 2), 7.5, "D", False),
        ],
        DETECTIONS_SCHEMA,
    )

    result = daily_summary(detections, divisions, days)
    _assert_schema(result, DAILY_SUMMARY_FIELDS)
    rows = _keyed(result, "division_id", "summary_date")
    assert len(rows) == 6

    first = rows[("D1", date(2025, 1, 1))]
    assert first["country_code"] == "CHL"
    assert first["country_name"] == "Chile"
    assert first["division_name"] == "A"
    assert first["detections"] == 1
    assert first["frp_total_mw"] == pytest.approx(10.0)
    assert first["is_provisional"] is False

    zero_d1_day2 = rows[("D1", date(2025, 1, 2))]
    assert zero_d1_day2["detections"] == 0
    assert zero_d1_day2["frp_total_mw"] == pytest.approx(0.0)
    assert zero_d1_day2["is_provisional"] is True

    zero_day = rows[("D1", date(2025, 1, 3))]
    assert zero_day["detections"] == 0
    assert zero_day["frp_total_mw"] == pytest.approx(0.0)
    assert zero_day["is_provisional"] is True

    assert rows[("D2", date(2025, 1, 1))]["detections"] == 0
    assert rows[("D2", date(2025, 1, 1))]["is_provisional"] is False
    second = rows[("D2", date(2025, 1, 2))]
    assert second["detections"] == 1
    assert second["frp_total_mw"] == pytest.approx(7.5)
    assert second["is_provisional"] is True
    assert rows[("D2", date(2025, 1, 3))]["detections"] == 0


def _progress_fixture(spark):
    rows = [
        _daily(date(2025, 1, 1), "CHL", "Chile", "D1", "A", 3, 30.0, False),
        _daily(date(2025, 1, 1), "ARG", "Argentina", "D2", "B", 2, 20.0, False),
        _daily(date(2025, 1, 2), "CHL", "Chile", "D1", "A", 4, 40.0, True),
        _daily(date(2025, 1, 2), "ARG", "Argentina", "D2", "B", 3, 30.0, True),
        _daily(date(2026, 1, 1), "CHL", "Chile", "D1", "A", 10, 100.0, False),
        _daily(date(2026, 1, 1), "ARG", "Argentina", "D2", "B", 1, 10.0, False),
        _daily(date(2026, 1, 2), "CHL", "Chile", "D1", "A", 5, 50.0, True),
        _daily(date(2026, 1, 2), "ARG", "Argentina", "D2", "B", 2, 20.0, True),
        _daily(date(2026, 1, 3), "CHL", "Chile", "D1", "A", 2, 20.0, False),
        _daily(date(2026, 1, 3), "ARG", "Argentina", "D2", "B", 0, 0.0, False),
    ]
    return _frame(spark, rows, DAILY_SCHEMA)


def test_yearly_progress_cumulative_base_comparison_and_provisional(spark):
    daily = _progress_fixture(spark)
    result = yearly_progress(daily, base_year=2025, min_base=5)
    _assert_schema(result, YEARLY_PROGRESS_FIELDS)
    rows = _keyed(result, "country_code", "summary_date")
    assert len(rows) == 15

    chl_jan1 = rows[("CHL", date(2025, 1, 1))]
    assert chl_jan1["year"] == 2025
    assert chl_jan1["month_day"] == "01-01"
    assert chl_jan1["cumulative_detections"] == 3
    assert chl_jan1["cumulative_frp_mw"] == pytest.approx(30.0)
    assert chl_jan1["base_cumulative_detections"] == 3
    assert chl_jan1["difference"] == 0
    assert chl_jan1["difference_pct"] is None
    assert chl_jan1["is_provisional"] is False

    chl_jan2_2025 = rows[("CHL", date(2025, 1, 2))]
    assert chl_jan2_2025["cumulative_detections"] == 7
    assert chl_jan2_2025["base_cumulative_detections"] == 7
    assert chl_jan2_2025["difference"] == 0
    assert chl_jan2_2025["difference_pct"] == pytest.approx(0.0)
    assert chl_jan2_2025["is_provisional"] is True

    latam_2025 = rows[("LATAM", date(2025, 1, 2))]
    assert latam_2025["country_name"] == "LATAM"
    assert latam_2025["cumulative_detections"] == 12
    assert latam_2025["base_cumulative_detections"] == 12
    assert latam_2025["difference_pct"] == pytest.approx(0.0)

    assert rows[("CHL", date(2026, 1, 1))]["base_cumulative_detections"] == 3
    assert rows[("CHL", date(2026, 1, 1))]["difference"] == 7
    assert rows[("CHL", date(2026, 1, 1))]["difference_pct"] is None
    assert rows[("CHL", date(2026, 1, 1))]["is_provisional"] is False

    chl_jan2_2026 = rows[("CHL", date(2026, 1, 2))]
    assert chl_jan2_2026["cumulative_detections"] == 15
    assert chl_jan2_2026["cumulative_frp_mw"] == pytest.approx(150.0)
    assert chl_jan2_2026["base_cumulative_detections"] == 7
    assert chl_jan2_2026["difference"] == 8
    assert chl_jan2_2026["difference_pct"] == pytest.approx(800.0 / 7.0)
    assert chl_jan2_2026["is_provisional"] is True

    arg_jan2 = rows[("ARG", date(2026, 1, 2))]
    assert arg_jan2["cumulative_detections"] == 3
    assert arg_jan2["base_cumulative_detections"] == 5
    assert arg_jan2["difference"] == -2
    assert arg_jan2["difference_pct"] == pytest.approx(-40.0)
    assert arg_jan2["is_provisional"] is True

    latam_jan2 = rows[("LATAM", date(2026, 1, 2))]
    assert latam_jan2["cumulative_detections"] == 18
    assert latam_jan2["base_cumulative_detections"] == 12
    assert latam_jan2["difference"] == 6
    assert latam_jan2["difference_pct"] == pytest.approx(50.0)

    for code in ("CHL", "ARG", "LATAM"):
        jan3 = rows[(code, date(2026, 1, 3))]
        assert jan3["base_cumulative_detections"] is None
        assert jan3["difference"] is None
        assert jan3["difference_pct"] is None
        assert jan3["is_provisional"] is True
    assert rows[("CHL", date(2026, 1, 3))]["cumulative_detections"] == 17
    assert rows[("ARG", date(2026, 1, 3))]["cumulative_detections"] == 3
    assert rows[("LATAM", date(2026, 1, 3))]["cumulative_detections"] == 20

    for day in (date(2025, 1, 1), date(2025, 1, 2), date(2026, 1, 1),
                date(2026, 1, 2), date(2026, 1, 3)):
        latam_total = rows[("LATAM", day)]
        countries = [rows[(code, day)] for code in ("CHL", "ARG")]
        assert latam_total["cumulative_detections"] == sum(
            item["cumulative_detections"] for item in countries
        )


def test_yearly_progress_leap_day_uses_base_feb_28_when_base_not_leap(spark):
    chl = ("CHL", "Chile", "D1", "A")
    raw = [
        (date(2024, 1, 1), *chl, 1, 1.0, False),
        (date(2024, 2, 28), *chl, 1, 1.0, False),
        (date(2024, 2, 29), *chl, 2, 2.0, False),
        (date(2025, 1, 1), *chl, 10, 10.0, False),
        (date(2025, 2, 28), *chl, 5, 5.0, False),
        (date(2028, 1, 1), *chl, 20, 20.0, False),
        (date(2028, 2, 28), *chl, 5, 5.0, False),
        (date(2028, 2, 29), *chl, 7, 7.0, False),
    ]
    daily = _frame(spark, raw, DAILY_SCHEMA)

    non_leap_base = yearly_progress(daily, base_year=2025, min_base=0)
    rows = _keyed(non_leap_base, "country_code", "summary_date")
    leap_row = rows[("CHL", date(2028, 2, 29))]
    assert leap_row["month_day"] == "02-29"
    assert leap_row["cumulative_detections"] == 32
    assert leap_row["base_cumulative_detections"] == 15
    assert leap_row["difference"] == 17
    assert leap_row["difference_pct"] == pytest.approx(100.0 * 17.0 / 15.0)
    feb28_row = rows[("CHL", date(2028, 2, 28))]
    assert feb28_row["base_cumulative_detections"] == 15
    assert feb28_row["difference"] == 10
    assert rows[("CHL", date(2025, 2, 28))]["difference"] == 0

    leap_base = yearly_progress(daily, base_year=2024, min_base=0)
    leap_rows = _keyed(leap_base, "country_code", "summary_date")
    leap_leap_row = leap_rows[("CHL", date(2028, 2, 29))]
    assert leap_leap_row["base_cumulative_detections"] == 4
    assert leap_leap_row["difference"] == 28
    assert leap_leap_row["difference_pct"] == pytest.approx(700.0)


def test_yearly_progress_skips_dates_not_ingested_and_years_not_starting_jan_1(spark):
    rows = [
        _daily(date(2025, 1, 1), "CHL", "Chile", "D1", "A", 1, 1.0, False),
        _daily(date(2025, 1, 3), "CHL", "Chile", "D1", "A", 2, 2.0, False),
        _daily(date(2026, 1, 2), "CHL", "Chile", "D1", "A", 5, 5.0, False),
        _daily(date(2026, 1, 3), "CHL", "Chile", "D1", "A", 1, 1.0, False),
    ]
    daily = _frame(spark, rows, DAILY_SCHEMA)
    result = yearly_progress(daily, base_year=2025, min_base=0)
    _assert_schema(result, YEARLY_PROGRESS_FIELDS)
    result_rows = _keyed(result, "country_code", "summary_date")
    assert set(result_rows) == {
        ("CHL", date(2025, 1, 1)),
        ("CHL", date(2025, 1, 3)),
        ("LATAM", date(2025, 1, 1)),
        ("LATAM", date(2025, 1, 3)),
    }
    assert result_rows[("CHL", date(2025, 1, 1))]["cumulative_detections"] == 1
    assert result_rows[("CHL", date(2025, 1, 3))]["cumulative_detections"] == 3
    assert result_rows[("CHL", date(2025, 1, 3))]["base_cumulative_detections"] == 3


def test_fire_intensity_monthly_metrics_and_latam_totals(spark):
    divisions = _frame(
        spark,
        [
            _division("D1", "CHL", "Chile", "A"),
            _division("D2", "ARG", "Argentina", "B"),
        ],
        DIVISIONS_SCHEMA,
    )
    detections = _frame(
        spark,
        [
            ("D1", date(2025, 1, 5), 10.0, "N", False),
            ("D1", date(2025, 1, 10), 20.0, "D", False),
            ("D1", date(2025, 1, 15), 30.0, "N", False),
            ("D1", date(2025, 1, 20), 100.0, "D", True),
            ("D1", date(2025, 2, 3), 5.0, "D", False),
            ("D2", date(2025, 1, 7), 50.0, "N", False),
            ("D2", date(2025, 1, 8), 50.0, "N", False),
        ],
        DETECTIONS_SCHEMA,
    )
    result = fire_intensity(detections, divisions)
    _assert_schema(result, FIRE_INTENSITY_FIELDS)
    rows = _keyed(result, "country_code", "year", "month")

    chile = rows[("CHL", 2025, 1)]
    assert chile["country_name"] == "Chile"
    assert chile["detections"] == 3
    assert chile["frp_mean_mw"] == pytest.approx(20.0)
    assert chile["frp_median_mw"] == pytest.approx(20.0)
    assert chile["frp_p95_mw"] == pytest.approx(30.0)
    assert chile["frp_max_mw"] == pytest.approx(30.0)
    assert chile["night_share"] == pytest.approx(2.0 / 3.0)

    argentina = rows[("ARG", 2025, 1)]
    assert argentina["detections"] == 2
    assert argentina["frp_mean_mw"] == pytest.approx(50.0)
    assert argentina["frp_median_mw"] == pytest.approx(50.0)
    assert argentina["frp_p95_mw"] == pytest.approx(50.0)
    assert argentina["frp_max_mw"] == pytest.approx(50.0)
    assert argentina["night_share"] == pytest.approx(1.0)

    latam = rows[("LATAM", 2025, 1)]
    assert latam["country_name"] == "LATAM"
    assert latam["detections"] == 5
    assert latam["frp_mean_mw"] == pytest.approx(32.0)
    assert latam["frp_median_mw"] == pytest.approx(30.0)
    assert latam["frp_p95_mw"] == pytest.approx(50.0)
    assert latam["frp_max_mw"] == pytest.approx(50.0)
    assert latam["night_share"] == pytest.approx(0.8)

    chile_feb = rows[("CHL", 2025, 2)]
    assert chile_feb["detections"] == 1
    assert chile_feb["frp_p95_mw"] == pytest.approx(5.0)
    assert chile_feb["night_share"] == pytest.approx(0.0)

    assert latam["detections"] == chile["detections"] + argentina["detections"]
    assert rows[("LATAM", 2025, 2)]["detections"] == chile_feb["detections"]


def test_geographic_summary_zero_divisions_density_and_deterministic_rank(spark):
    divisions = _frame(
        spark,
        [
            _division("D1", "CHL", "Chile", "A", 2000.0),
            _division("D2", "CHL", "Chile", "B", 500.0),
            _division("D3", "ARG", "Argentina", "C", 1000.0),
        ],
        DIVISIONS_SCHEMA,
    )
    rows = [
        _daily(date(2025, 1, 10), "CHL", "Chile", "D1", "A", 10, 100.0),
        _daily(date(2025, 1, 11), "CHL", "Chile", "D1", "A", 5, 50.0),
        _daily(date(2025, 1, 10), "CHL", "Chile", "D2", "B", 15, 30.0),
        _daily(date(2026, 2, 1), "CHL", "Chile", "D2", "B", 5, 10.0),
    ]
    daily = _frame(spark, rows, DAILY_SCHEMA)
    result = geographic_summary(daily, divisions)
    _assert_schema(result, GEOGRAPHIC_SUMMARY_FIELDS)
    keyed = _keyed(result, "year", "division_id")
    assert len(keyed) == 6

    d1_2025 = keyed[(2025, "D1")]
    assert d1_2025["country_code"] == "CHL"
    assert d1_2025["detections"] == 15
    assert d1_2025["frp_total_mw"] == pytest.approx(150.0)
    assert d1_2025["detections_per_1000_km2"] == pytest.approx(7.5)
    assert d1_2025["rank_in_year"] == 1

    d2_2025 = keyed[(2025, "D2")]
    assert d2_2025["detections"] == 15
    assert d2_2025["frp_total_mw"] == pytest.approx(30.0)
    assert d2_2025["detections_per_1000_km2"] == pytest.approx(30.0)
    assert d2_2025["rank_in_year"] == 2

    d3_2025 = keyed[(2025, "D3")]
    assert d3_2025["country_name"] == "Argentina"
    assert d3_2025["detections"] == 0
    assert d3_2025["frp_total_mw"] == pytest.approx(0.0)
    assert d3_2025["detections_per_1000_km2"] == pytest.approx(0.0)
    assert d3_2025["rank_in_year"] == 3

    assert keyed[(2026, "D2")]["detections"] == 5
    assert keyed[(2026, "D2")]["detections_per_1000_km2"] == pytest.approx(10.0)
    assert keyed[(2026, "D2")]["rank_in_year"] == 1
    assert keyed[(2026, "D1")]["detections"] == 0
    assert keyed[(2026, "D1")]["rank_in_year"] == 2
    assert keyed[(2026, "D3")]["detections"] == 0
    assert keyed[(2026, "D3")]["rank_in_year"] == 3


def test_weather_context_averages_points_and_restricts_detections_to_weather_days(spark):
    daily = _frame(
        spark,
        [
            _daily(date(2025, 1, 1), "CHL", "Chile", "D1", "A", 4),
            _daily(date(2025, 1, 2), "CHL", "Chile", "D1", "A", 6),
            _daily(date(2025, 1, 3), "CHL", "Chile", "D1", "A", 100),
            _daily(date(2025, 2, 1), "CHL", "Chile", "D1", "A", 8),
            _daily(date(2025, 1, 1), "ARG", "Argentina", "D2", "B", 7),
            _daily(date(2025, 1, 2), "ARG", "Argentina", "D2", "B", 9),
            _daily(date(2025, 1, 1), "ARG", "Argentina", "D3", "C", 50),
        ],
        DAILY_SCHEMA,
    )
    weather = _frame(
        spark,
        [
            ("D1", date(2025, 1, 1), 20.0, 10.0, 15.0, 40.0, 1.0, 2.0),
            ("D1", date(2025, 1, 1), 30.0, 20.0, 25.0, 60.0, 3.0, 4.0),
            ("D1", date(2025, 1, 2), 15.0, 5.0, 10.0, 30.0, 0.5, 1.0),
            ("D2", date(2025, 1, 1), 10.0, 1.0, 5.0, 20.0, 0.2, 0.5),
            ("D2", date(2025, 2, 1), 12.0, 2.0, 6.0, 25.0, 0.3, 1.2),
        ],
        WEATHER_SCHEMA,
    )
    result = weather_context(daily, weather)
    _assert_schema(result, WEATHER_CONTEXT_FIELDS)
    rows = _keyed(result, "division_id", "year", "month")
    assert set(rows) == {
        ("D1", 2025, 1),
        ("D2", 2025, 1),
        ("D2", 2025, 2),
    }

    d1 = rows[("D1", 2025, 1)]
    assert d1["country_code"] == "CHL"
    assert d1["country_name"] == "Chile"
    assert d1["division_name"] == "A"
    assert d1["detections"] == 10
    assert d1["weather_days"] == 2
    assert d1["temperature_max_mean_c"] == pytest.approx(20.0)
    assert d1["precipitation_total_mm"] == pytest.approx(20.0)
    assert d1["wind_speed_max_mean_kmh"] == pytest.approx(15.0)
    assert d1["relative_humidity_min_mean_pct"] == pytest.approx(40.0)
    assert d1["vpd_max_mean_kpa"] == pytest.approx(1.25)
    assert d1["et0_total_mm"] == pytest.approx(4.0)

    d2_jan = rows[("D2", 2025, 1)]
    assert d2_jan["detections"] == 7
    assert d2_jan["weather_days"] == 1
    assert d2_jan["temperature_max_mean_c"] == pytest.approx(10.0)
    assert d2_jan["precipitation_total_mm"] == pytest.approx(1.0)
    assert d2_jan["wind_speed_max_mean_kmh"] == pytest.approx(5.0)
    assert d2_jan["relative_humidity_min_mean_pct"] == pytest.approx(20.0)
    assert d2_jan["vpd_max_mean_kpa"] == pytest.approx(0.2)
    assert d2_jan["et0_total_mm"] == pytest.approx(0.5)

    d2_feb = rows[("D2", 2025, 2)]
    assert d2_feb["detections"] == 0
    assert d2_feb["weather_days"] == 1
    assert d2_feb["temperature_max_mean_c"] == pytest.approx(12.0)
    assert d2_feb["precipitation_total_mm"] == pytest.approx(2.0)
    assert d2_feb["et0_total_mm"] == pytest.approx(1.2)


def test_empty_inputs_keep_contract_schemas(spark):
    divisions = _frame(spark, [], DIVISIONS_SCHEMA)
    detections = _frame(spark, [], DETECTIONS_SCHEMA)
    days = _frame(spark, [], DAYS_SCHEMA)
    daily = _frame(spark, [], DAILY_SCHEMA)
    weather = _frame(spark, [], WEATHER_SCHEMA)

    checks = [
        (daily_summary(detections, divisions, days), DAILY_SUMMARY_FIELDS),
        (yearly_progress(daily, 2025, 50), YEARLY_PROGRESS_FIELDS),
        (fire_intensity(detections, divisions), FIRE_INTENSITY_FIELDS),
        (geographic_summary(daily, divisions), GEOGRAPHIC_SUMMARY_FIELDS),
        (weather_context(daily, weather), WEATHER_CONTEXT_FIELDS),
    ]
    for result, expected in checks:
        _assert_schema(result, expected)
        assert result.count() == 0
