"""Filas y carga de bronze para detecciones e historial de ingesta de FIRMS."""
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd

SOURCE_COLUMNS = [
    "latitude", "longitude", "bright_ti4", "scan", "track", "acq_date",
    "acq_time", "satellite", "instrument", "confidence", "version",
    "bright_ti5", "frp", "daynight", "type",
]
DETECTION_COLUMNS = SOURCE_COLUMNS + ["product", "batch_id", "ingested_at"]
LOG_COLUMNS = ["batch_id", "product", "acq_date", "row_count", "ingested_at"]


def detection_rows(
    df: pd.DataFrame,
    product: str,
    batch_id: str,
    ingested_at: datetime | pd.Timestamp,
) -> pd.DataFrame:
    """Agrega producto, lote y marca de ingesta a las detecciones crudas."""
    result = df.copy()
    if "type" not in result.columns:
        result["type"] = None
    result = result[SOURCE_COLUMNS].copy()
    result["product"] = product
    result["batch_id"] = batch_id
    stamp = pd.Timestamp(ingested_at)
    result["ingested_at"] = pd.to_datetime(
        pd.Series([stamp] * len(result), index=result.index)
    )
    return result[DETECTION_COLUMNS]


def log_rows(
    df: pd.DataFrame,
    product: str,
    start: date,
    end: date,
    batch_id: str,
    ingested_at: datetime | pd.Timestamp,
) -> pd.DataFrame:
    """Cuenta filas por día pedido, incluidos los días sin detecciones."""
    counts: dict[date, int] = {}
    if len(df):
        dates = pd.to_datetime(df["acq_date"], format="%Y-%m-%d").dt.date
        counts = {day: int(count) for day, count in dates.value_counts().items()}
    days: list[date] = []
    row_counts: list[int] = []
    day = start
    while day <= end:
        days.append(day)
        row_counts.append(counts.get(day, 0))
        day += timedelta(days=1)
    stamp = pd.Timestamp(ingested_at)
    return pd.DataFrame(
        {
            "batch_id": pd.Series([batch_id] * len(days), dtype="object"),
            "product": pd.Series([product] * len(days), dtype="object"),
            "acq_date": pd.Series(days, dtype="object"),
            "row_count": pd.Series(row_counts, dtype="int64"),
            "ingested_at": pd.to_datetime(
                pd.Series([stamp] * len(days), dtype="object")
            ),
        },
        columns=LOG_COLUMNS,
    )


def _spark_value(value: Any) -> Any:
    """Convierte valores de pandas a tipos que Spark acepta."""
    if value is None or pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        if value.tzinfo is not None:
            value = value.tz_convert("UTC").tz_localize(None)
        return value.to_pydatetime()
    if hasattr(value, "item"):
        return value.item()
    return value


def append(spark: Any, pdf: pd.DataFrame, table: str) -> None:
    """Agrega ``pdf`` a ``table`` con el esquema de la tabla destino.

    El llamador debe escribir las detecciones antes de agregar su log.
    """
    schema = spark.table(table).schema
    columns = [field.name for field in schema.fields]
    rows = [
        tuple(_spark_value(value) for value in record)
        for record in pdf[columns].itertuples(index=False, name=None)
    ]
    spark.createDataFrame(rows, schema=schema).write.mode("append").saveAsTable(table)
