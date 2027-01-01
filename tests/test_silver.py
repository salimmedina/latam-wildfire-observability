"""Pruebas de bronze con Spark y transformaciones de silver."""
from datetime import date, datetime
import os
import time

import pandas as pd
import pytest
from pyspark.sql import SparkSession, functions as F
from pyspark.sql.types import (
    BooleanType,
    DateType,
    DoubleType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)

from src.bronze.load_bronze import append, detection_rows, log_rows
from src.ingestion.nasa_firms_api import (
    PRODUCT_NRT,
    PRODUCT_SP,
    SP_COLUMNS,
)
from src.silver.clean_detections import (
    drop_invalid,
    flag_static_sources,
    static_sources,
)
from src.silver.normalize_columns import normalize
from src.silver.remove_duplicates import (
    current_batches,
    drop_duplicates,
    keep_current,
)

BRONZE_COLUMNS = SP_COLUMNS + ["product", "batch_id", "ingested_at"]
INGESTED_AT = datetime(2025, 1, 4, 12, 0, 0)


@pytest.fixture(scope="module")
def spark(tmp_path_factory):
    previous_tz = os.environ.get("TZ")
    os.environ["TZ"] = "UTC"
    time.tzset()
    warehouse = tmp_path_factory.mktemp("warehouse")
    session = (
        SparkSession.builder.master("local[2]")
        .appName("wildfire-silver-tests")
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


def _bronze_row(**overrides):
    row = {
        "latitude": "-33.4489",
        "longitude": "-70.6693",
        "bright_ti4": "305.5",
        "scan": "1.0",
        "track": "1.0",
        "acq_date": "2025-01-02",
        "acq_time": "256",
        "satellite": "NOAA-20",
        "instrument": "VIIRS",
        "confidence": "n",
        "version": "2.0",
        "bright_ti5": "285.25",
        "frp": "12.5",
        "daynight": "D",
        "type": "1",
        "product": PRODUCT_SP,
        "batch_id": "batch-1",
        "ingested_at": INGESTED_AT,
    }
    row.update(overrides)
    return row


def _bronze(spark, rows):
    schema = StructType(
        [
            StructField(
                field,
                TimestampType() if field == "ingested_at" else StringType(),
                True,
            )
            for field in BRONZE_COLUMNS
        ]
    )
    data = [tuple(row[field] for field in BRONZE_COLUMNS) for row in rows]
    return spark.createDataFrame(data, schema=schema)


def _log_row(**overrides):
    row = {
        "batch_id": "batch-1",
        "product": PRODUCT_SP,
        "acq_date": date(2025, 1, 1),
        "row_count": 1,
        "ingested_at": datetime(2025, 1, 2, 12, 0, 0),
    }
    row.update(overrides)
    return row


def _log(spark, rows):
    schema = StructType(
        [
            StructField("batch_id", StringType(), True),
            StructField("product", StringType(), True),
            StructField("acq_date", DateType(), True),
            StructField("row_count", LongType(), True),
            StructField("ingested_at", TimestampType(), True),
        ]
    )
    data = [tuple(row[field] for field in schema.fieldNames()) for row in rows]
    return spark.createDataFrame(data, schema=schema)


def _sample_log_rows():
    return [
        _log_row(
            batch_id="nrt-old", product=PRODUCT_NRT,
            acq_date=date(2025, 1, 1), row_count=10,
            ingested_at=datetime(2025, 1, 5, 10, 0, 0),
        ),
        _log_row(
            batch_id="nrt-new", product=PRODUCT_NRT,
            acq_date=date(2025, 1, 1), row_count=8,
            ingested_at=datetime(2025, 1, 6, 10, 0, 0),
        ),
        _log_row(
            batch_id="sp-old", product=PRODUCT_SP,
            acq_date=date(2025, 1, 1), row_count=3,
            ingested_at=datetime(2025, 1, 3, 10, 0, 0),
        ),
        _log_row(
            batch_id="nrt-1", product=PRODUCT_NRT,
            acq_date=date(2025, 1, 2), row_count=5,
            ingested_at=datetime(2025, 1, 4, 10, 0, 0),
        ),
        _log_row(
            batch_id="nrt-2", product=PRODUCT_NRT,
            acq_date=date(2025, 1, 2), row_count=4,
            ingested_at=datetime(2025, 1, 5, 10, 0, 0),
        ),
        _log_row(
            batch_id="sp-many", product=PRODUCT_SP,
            acq_date=date(2025, 1, 3), row_count=5,
            ingested_at=datetime(2025, 1, 4, 10, 0, 0),
        ),
        _log_row(
            batch_id="sp-few", product=PRODUCT_SP,
            acq_date=date(2025, 1, 3), row_count=2,
            ingested_at=datetime(2025, 1, 6, 10, 0, 0),
        ),
    ]


def test_normalize_types_confidence_timestamp_and_provisional(spark):
    bronze = _bronze(
        spark,
        [
            _bronze_row(
                acq_date="2025-01-02", acq_time="256", confidence="h",
                latitude="-33.4489", longitude="-70.6693",
                bright_ti4="305.5", bright_ti5="285.25", frp="12.5",
                product=PRODUCT_SP,
            ),
            _bronze_row(
                acq_date="2025-01-03", acq_time="5", confidence="l",
                latitude="10.5", longitude="-75.25",
                product=PRODUCT_NRT,
            ),
            _bronze_row(
                acq_date="2025-01-04", acq_time="2359", confidence="n",
                product=PRODUCT_NRT,
            ),
        ],
    )

    result = normalize(bronze)
    assert result.columns == [
        "acq_date", "acq_timestamp", "latitude", "longitude", "confidence",
        "frp_mw", "brightness_ti4_k", "brightness_ti5_k", "daynight",
        "satellite", "product", "is_provisional", "batch_id",
    ]
    types = {field.name: type(field.dataType) for field in result.schema.fields}
    assert types["acq_date"] is DateType
    assert types["acq_timestamp"] is TimestampType
    assert types["latitude"] is DoubleType
    assert types["longitude"] is DoubleType
    assert types["frp_mw"] is DoubleType
    assert types["brightness_ti4_k"] is DoubleType
    assert types["brightness_ti5_k"] is DoubleType
    assert types["is_provisional"] is BooleanType

    rows = {row.acq_date: row for row in result.collect()}
    first = rows[date(2025, 1, 2)]
    assert first.acq_timestamp == datetime(2025, 1, 2, 2, 56)
    assert first.latitude == -33.4489
    assert first.longitude == -70.6693
    assert first.confidence == "high"
    assert first.frp_mw == 12.5
    assert first.brightness_ti4_k == 305.5
    assert first.brightness_ti5_k == 285.25
    assert first.is_provisional is False

    low = rows[date(2025, 1, 3)]
    assert low.acq_timestamp == datetime(2025, 1, 3, 0, 5)
    assert low.confidence == "low"
    assert low.is_provisional is True

    nominal = rows[date(2025, 1, 4)]
    assert nominal.acq_timestamp == datetime(2025, 1, 4, 23, 59)
    assert nominal.confidence == "nominal"


def test_drop_invalid_removes_low_confidence_bad_coordinates_and_null_dates(spark):
    rows = [
        _bronze_row(latitude="-33.44", longitude="-70.66"),
        _bronze_row(latitude="-90.0", longitude="180.0", confidence="h"),
        _bronze_row(confidence="l"),
        _bronze_row(latitude=None),
        _bronze_row(longitude=None),
        _bronze_row(latitude="90.0001"),
        _bronze_row(latitude="-90.0001"),
        _bronze_row(longitude="180.0001"),
        _bronze_row(longitude="-180.0001"),
        _bronze_row(acq_date=None),
        _bronze_row(acq_time=None),
        _bronze_row(acq_date="no-es-fecha"),
        _bronze_row(confidence=None),
    ]
    result = drop_invalid(normalize(_bronze(spark, rows)))

    coordinates = {(row.latitude, row.longitude) for row in result.collect()}
    assert coordinates == {(-33.44, -70.66), (-90.0, 180.0)}


def test_static_sources_uses_sp_types_and_floor_cells(spark):
    rows = [
        _bronze_row(latitude="-33.4489", longitude="-70.6693", type="1"),
        _bronze_row(latitude="-33.4490", longitude="-70.6691", type="2"),
        _bronze_row(latitude="-33.44", longitude="10.29", type="1"),
        _bronze_row(latitude="-33.5", longitude="-70.5", type="1"),
        _bronze_row(latitude="-33.4489", longitude="-70.6693", type="3"),
        _bronze_row(
            latitude="-33.4489", longitude="-70.6693", type="1",
            product=PRODUCT_NRT,
        ),
        _bronze_row(latitude="-33.4489", longitude="-70.6693", type=None),
    ]
    static = static_sources(_bronze(spark, rows))

    assert static.columns == ["cell_lat", "cell_lon", "detection_count"]
    types = {field.name: type(field.dataType) for field in static.schema.fields}
    assert types == {
        "cell_lat": IntegerType,
        "cell_lon": IntegerType,
        "detection_count": LongType,
    }
    counts = {
        (row.cell_lat, row.cell_lon): row.detection_count
        for row in static.collect()
    }
    assert counts == {
        (-3345, -7067): 2,
        (-3344, 1029): 1,
        (-3350, -7050): 1,
    }


def test_flag_static_sources_is_non_null_boolean_and_negative_floor(spark):
    static_schema = StructType(
        [
            StructField("cell_lat", IntegerType(), True),
            StructField("cell_lon", IntegerType(), True),
            StructField("detection_count", LongType(), True),
        ]
    )
    static = spark.createDataFrame(
        [
            (-3345, -7067, 2),
            (-1, -1, 1),
            (-3345, -7067, 2),
        ],
        schema=static_schema,
    )
    schema = StructType(
        [
            StructField("detection_id", StringType(), True),
            StructField("latitude", DoubleType(), True),
            StructField("longitude", DoubleType(), True),
        ]
    )
    detections = spark.createDataFrame(
        [
            ("d1", -33.4489, -70.6693),
            ("d2", -33.44, 10.29),
            ("d3", -0.01, -0.01),
            ("d4", 0.009, 0.009),
            ("d5", None, -70.6693),
            ("d6", -33.4489, None),
        ],
        schema=schema,
    )

    result = flag_static_sources(detections, static)

    assert result.columns == ["detection_id", "latitude", "longitude", "is_static_source"]
    rows = {
        row.detection_id: row.is_static_source for row in result.collect()
    }
    assert rows == {
        "d1": True,
        "d2": False,
        "d3": True,
        "d4": False,
        "d5": False,
        "d6": False,
    }
    assert all(isinstance(value, bool) for value in rows.values())


def test_current_batches_prefers_sp_then_latest_ingested(spark):
    current = current_batches(_log(spark, _sample_log_rows()))

    assert current.columns == ["acq_date", "product", "batch_id"]
    chosen = {
        row.acq_date: (row.product, row.batch_id)
        for row in current.collect()
    }
    assert chosen == {
        date(2025, 1, 1): (PRODUCT_SP, "sp-old"),
        date(2025, 1, 2): (PRODUCT_NRT, "nrt-2"),
        date(2025, 1, 3): (PRODUCT_SP, "sp-few"),
    }


def test_keep_current_semi_joins_all_three_keys_and_reloaded_fewer_rows(spark):
    current = current_batches(_log(spark, _sample_log_rows()))
    schema = StructType(
        [
            StructField("detection_id", StringType(), True),
            StructField("acq_date", DateType(), True),
            StructField("product", StringType(), True),
            StructField("batch_id", StringType(), True),
        ]
    )
    rows = [
        ("keep-d1-sp", date(2025, 1, 1), PRODUCT_SP, "sp-old"),
        ("drop-d1-nrt", date(2025, 1, 1), PRODUCT_NRT, "nrt-new"),
        ("drop-d1-batch", date(2025, 1, 1), PRODUCT_SP, "sp-other"),
        ("drop-d2-old", date(2025, 1, 2), PRODUCT_NRT, "nrt-1"),
        ("keep-d2", date(2025, 1, 2), PRODUCT_NRT, "nrt-2"),
    ]
    rows += [
        (f"drop-d3-many-{index}", date(2025, 1, 3), PRODUCT_SP, "sp-many")
        for index in range(5)
    ]
    rows += [
        (f"keep-d3-few-{index}", date(2025, 1, 3), PRODUCT_SP, "sp-few")
        for index in range(2)
    ]
    detections = spark.createDataFrame(rows, schema=schema)

    result = keep_current(detections, current)

    assert result.columns == ["detection_id", "acq_date", "product", "batch_id"]
    kept = sorted(row.detection_id for row in result.collect())
    assert kept == ["keep-d1-sp", "keep-d2", "keep-d3-few-0", "keep-d3-few-1"]


def test_drop_duplicates_uses_keys_and_builds_stable_detection_id(spark):
    schema = StructType(
        [
            StructField("latitude", DoubleType(), True),
            StructField("longitude", DoubleType(), True),
            StructField("acq_timestamp", TimestampType(), True),
            StructField("satellite", StringType(), True),
            StructField("confidence", StringType(), True),
            StructField("batch_id", StringType(), True),
        ]
    )
    base = (-33.44, -70.66, datetime(2025, 1, 2, 2, 56), "NOAA-20", "nominal", "b1")
    rows = [
        base,
        (-33.44, -70.66, datetime(2025, 1, 2, 2, 56), "NOAA-20", "high", "b2"),
        (-33.44, -70.66, datetime(2025, 1, 2, 2, 56), "NOAA-21", "nominal", "b1"),
        (-33.44, -70.66, datetime(2025, 1, 2, 3, 56), "NOAA-20", "nominal", "b1"),
        (-33.45, -70.66, datetime(2025, 1, 2, 2, 56), "NOAA-20", "nominal", "b1"),
        (-33.44, -70.67, datetime(2025, 1, 2, 2, 56), "NOAA-20", "nominal", "b1"),
    ]
    first = drop_duplicates(spark.createDataFrame(rows, schema=schema))

    assert len(first.collect()) == 5
    assert first.columns[0] == "detection_id"
    assert set(first.columns[1:]) == {
        "latitude", "longitude", "acq_timestamp", "satellite",
        "confidence", "batch_id",
    }
    ids = [row.detection_id for row in first.collect()]
    assert all(len(value) == 64 for value in ids)
    assert all(value == value.lower() for value in ids)
    assert len(set(ids)) == 5

    second = drop_duplicates(spark.createDataFrame(rows, schema=schema))
    assert {row.detection_id for row in second.collect()} == set(ids)

    base_id = next(
        row.detection_id
        for row in first.collect()
        if (row.latitude, row.longitude, row.acq_timestamp, row.satellite) == base[:4]
    )
    changed_extra = spark.createDataFrame(
        [(-33.44, -70.66, datetime(2025, 1, 2, 2, 56), "NOAA-20", "low", "other")],
        schema=schema,
    )
    same_key = drop_duplicates(changed_extra).collect()[0].detection_id
    assert same_key == base_id


def test_append_uses_target_table_schema(spark):
    detections_table = "bronze_firms_detections_test"
    log_table = "bronze_firms_ingestion_log_test"
    for name in (detections_table, log_table):
        spark.sql(f"DROP TABLE IF EXISTS {name}")
    try:
        spark.sql(
            f"""CREATE TABLE {detections_table} (
            latitude STRING, longitude STRING, bright_ti4 STRING, scan STRING,
            track STRING, acq_date STRING, acq_time STRING, satellite STRING,
            instrument STRING, confidence STRING, version STRING, bright_ti5 STRING,
            frp STRING, daynight STRING, type STRING, product STRING,
            batch_id STRING, ingested_at TIMESTAMP
            ) USING parquet"""
        )
        spark.sql(
            f"""CREATE TABLE {log_table} (
            batch_id STRING, product STRING, acq_date DATE, row_count BIGINT,
            ingested_at TIMESTAMP
            ) USING parquet"""
        )
        source = pd.DataFrame(
            [
                [
                    "-33.44", "-70.66", "305.5", "1.0", "1.0", "2025-01-01",
                    "256", "NOAA-20", "VIIRS", "n", "2.0", "285.0", "12.5",
                    "D", None,
                ],
                [
                    "-33.45", "-70.67", "306.5", "1.0", "1.0", "2025-01-02",
                    "5", "NOAA-20", "VIIRS", "h", "2.0", "286.0", "9.5",
                    "N", None,
                ],
            ],
            columns=SP_COLUMNS,
        )
        first = detection_rows(source, PRODUCT_NRT, "batch-1", INGESTED_AT)
        second = detection_rows(
            source.iloc[0:0].copy(), PRODUCT_NRT, "batch-2", INGESTED_AT
        )
        append(spark, first, detections_table)
        append(spark, second, detections_table)

        table = spark.table(detections_table)
        assert table.columns == BRONZE_COLUMNS
        assert table.count() == 2
        assert table.filter("type IS NULL").count() == 2
        assert table.filter("batch_id = 'batch-1'").count() == 2
        collected = table.orderBy("acq_date").collect()
        assert collected[0].latitude == "-33.44"
        assert collected[0].ingested_at == INGESTED_AT

        log = log_rows(
            source, PRODUCT_NRT, date(2025, 1, 1), date(2025, 1, 3),
            "batch-1", INGESTED_AT,
        )
        append(spark, log, log_table)
        log_table_df = spark.table(log_table)
        assert log_table_df.columns == ["batch_id", "product", "acq_date", "row_count", "ingested_at"]
        log_rows_collected = log_table_df.orderBy("acq_date").collect()
        assert [row.acq_date for row in log_rows_collected] == [
            date(2025, 1, 1), date(2025, 1, 2), date(2025, 1, 3)
        ]
        assert [row.row_count for row in log_rows_collected] == [1, 1, 0]
    finally:
        for name in (detections_table, log_table):
            spark.sql(f"DROP TABLE IF EXISTS {name}")


def test_silver_flow_composes(spark):
    bronze_rows = [
        _bronze_row(
            acq_date="2025-01-01", acq_time="256", confidence="h",
            latitude="-33.4489", longitude="-70.6693", type="1",
            product=PRODUCT_SP, batch_id="sp-1",
        ),
        _bronze_row(
            acq_date="2025-01-01", acq_time="256", confidence="h",
            latitude="-33.4489", longitude="-70.6693", type="1",
            product=PRODUCT_SP, batch_id="sp-1",
        ),
        _bronze_row(
            acq_date="2025-01-02", acq_time="5", confidence="n",
            latitude="-33.44", longitude="-70.66", type=None,
            product=PRODUCT_NRT, batch_id="nrt-old",
        ),
        _bronze_row(
            acq_date="2025-01-02", acq_time="5", confidence="n",
            latitude="-33.44", longitude="-70.66", type=None,
            product=PRODUCT_NRT, batch_id="nrt-new",
        ),
    ]
    log = _log(
        spark,
        [
            _log_row(
                batch_id="sp-1", product=PRODUCT_SP,
                acq_date=date(2025, 1, 1), row_count=2,
                ingested_at=datetime(2025, 1, 2, 1, 0, 0),
            ),
            _log_row(
                batch_id="nrt-old", product=PRODUCT_NRT,
                acq_date=date(2025, 1, 2), row_count=1,
                ingested_at=datetime(2025, 1, 3, 1, 0, 0),
            ),
            _log_row(
                batch_id="nrt-new", product=PRODUCT_NRT,
                acq_date=date(2025, 1, 2), row_count=1,
                ingested_at=datetime(2025, 1, 4, 1, 0, 0),
            ),
        ],
    )
    bronze = _bronze(spark, bronze_rows)
    static = static_sources(bronze)
    current = current_batches(log)

    result = flag_static_sources(
        drop_duplicates(
            keep_current(drop_invalid(normalize(bronze)), current)
        ),
        static,
    )

    rows = result.orderBy("acq_date").collect()
    assert len(rows) == 2
    assert rows[0].acq_date == date(2025, 1, 1)
    assert rows[0].batch_id == "sp-1"
    assert rows[0].is_static_source is True
    assert rows[0].is_provisional is False
    assert rows[1].acq_date == date(2025, 1, 2)
    assert rows[1].batch_id == "nrt-new"
    assert rows[1].is_static_source is False
    assert rows[1].is_provisional is True
