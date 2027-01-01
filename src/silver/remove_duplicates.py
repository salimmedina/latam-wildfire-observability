"""Lote vigente por día y deduplicación de detecciones."""
from pyspark.sql import DataFrame, Window, functions as F

SP_PRODUCT = "VIIRS_NOAA20_SP"
DETECTION_KEYS = ["latitude", "longitude", "acq_timestamp", "satellite"]


def current_batches(log: DataFrame) -> DataFrame:
    """Elige por acq_date SP sobre NRT y luego el último ingested_at."""
    priority = F.when(F.col("product") == SP_PRODUCT, F.lit(0)).otherwise(F.lit(1))
    order = Window.partitionBy("acq_date").orderBy(
        priority.asc(),
        F.col("ingested_at").desc_nulls_last(),
        F.col("batch_id").desc_nulls_last(),
    )
    return (
        log.withColumn("_rank", F.row_number().over(order))
        .filter(F.col("_rank") == 1)
        .select("acq_date", "product", "batch_id")
    )


def keep_current(detections: DataFrame, current: DataFrame) -> DataFrame:
    """Conserva solo detecciones cuyo día, producto y lote están vigentes."""
    keys = current.select("acq_date", "product", "batch_id")
    joined = detections.join(
        keys, on=["acq_date", "product", "batch_id"], how="left_semi"
    )
    return joined.select(*[F.col(column) for column in detections.columns])


def drop_duplicates(df: DataFrame) -> DataFrame:
    """Elimina duplicados por coordenadas, instante y satélite, y asigna id."""
    deduped = df.dropDuplicates(DETECTION_KEYS)
    hash_input = F.concat_ws(
        "|",
        F.coalesce(F.col("latitude").cast("string"), F.lit("")),
        F.coalesce(F.col("longitude").cast("string"), F.lit("")),
        F.coalesce(F.unix_micros(F.col("acq_timestamp")).cast("string"), F.lit("")),
        F.coalesce(F.col("satellite").cast("string"), F.lit("")),
    )
    detection_id = F.sha2(hash_input, 256).alias("detection_id")
    return deduped.select(detection_id, *[F.col(column) for column in deduped.columns])
