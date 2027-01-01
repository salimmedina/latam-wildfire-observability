"""Normalización de columnas de bronze a los tipos de silver."""
from pyspark.sql import Column, DataFrame, functions as F

NRT_PRODUCT = "VIIRS_NOAA20_NRT"


def _acq_timestamp() -> Column:
    """Construye el timestamp UTC a partir de fecha y hora HHMM sin ceros."""
    padded = F.lpad(F.col("acq_time").cast("string"), 4, "0")
    acq_date = F.to_date(F.col("acq_date"), "yyyy-MM-dd")
    return F.make_timestamp(
        F.year(acq_date),
        F.month(acq_date),
        F.dayofmonth(acq_date),
        F.substring(padded, 1, 2).cast("int"),
        F.substring(padded, 3, 2).cast("int"),
        F.lit(0),
        F.lit("UTC"),
    )


def normalize(df: DataFrame) -> DataFrame:
    """Convierte las columnas string de bronze a los tipos de silver."""
    confidence = (
        F.when(F.col("confidence") == "l", "low")
        .when(F.col("confidence") == "n", "nominal")
        .when(F.col("confidence") == "h", "high")
    )
    return df.select(
        F.to_date(F.col("acq_date"), "yyyy-MM-dd").alias("acq_date"),
        _acq_timestamp().alias("acq_timestamp"),
        F.col("latitude").cast("double").alias("latitude"),
        F.col("longitude").cast("double").alias("longitude"),
        confidence.alias("confidence"),
        F.col("frp").cast("double").alias("frp_mw"),
        F.col("bright_ti4").cast("double").alias("brightness_ti4_k"),
        F.col("bright_ti5").cast("double").alias("brightness_ti5_k"),
        F.col("daynight").alias("daynight"),
        F.col("satellite").alias("satellite"),
        F.col("product").alias("product"),
        F.when(F.col("product") == NRT_PRODUCT, F.lit(True))
        .otherwise(F.lit(False))
        .alias("is_provisional"),
        F.col("batch_id").alias("batch_id"),
    )
