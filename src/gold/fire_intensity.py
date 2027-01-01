"""Distribución mensual de la intensidad radiativa de las detecciones."""
from pyspark.sql import Column, DataFrame, functions as F

METRIC_COLUMNS = [
    "detections",
    "frp_mean_mw",
    "frp_median_mw",
    "frp_p95_mw",
    "frp_max_mw",
    "night_share",
]


def _metrics() -> list[Column]:
    """Expresiones de agregación mensual de intensidad."""
    count = F.count(F.lit(1))
    return [
        count.cast("long").alias("detections"),
        F.avg("frp_mw").cast("double").alias("frp_mean_mw"),
        F.percentile_approx("frp_mw", 0.5).cast("double").alias("frp_median_mw"),
        F.percentile_approx("frp_mw", 0.95).cast("double").alias("frp_p95_mw"),
        F.max("frp_mw").cast("double").alias("frp_max_mw"),
        (
            F.sum(F.when(F.col("daynight") == "N", 1).otherwise(0)).cast("double")
            / count.cast("double")
        )
        .cast("double")
        .alias("night_share"),
    ]


def fire_intensity(detections: DataFrame, divisions: DataFrame) -> DataFrame:
    """Métricas mensuales de FRP y nocturnidad por país y LATAM."""
    active = detections.filter(
        ~F.coalesce(F.col("is_static_source"), F.lit(False))
    )
    prepared = (
        active.select("division_id", "acq_date", "frp_mw", "daynight")
        .join(
            divisions.select("division_id", "country_code", "country_name"),
            on="division_id",
            how="inner",
        )
        .withColumn("year", F.year("acq_date").cast("int"))
        .withColumn("month", F.month("acq_date").cast("int"))
    )
    countries = prepared.groupBy(
        "country_code", "country_name", "year", "month"
    ).agg(*_metrics())
    latam = (
        prepared.groupBy("year", "month")
        .agg(*_metrics())
        .select(
            F.lit("LATAM").alias("country_code"),
            F.lit("LATAM").alias("country_name"),
            "year",
            "month",
            *METRIC_COLUMNS,
        )
    )
    return (
        countries.unionByName(latam)
        .select(
            "country_code",
            "country_name",
            F.col("year").cast("int").alias("year"),
            F.col("month").cast("int").alias("month"),
            F.col("detections").cast("long").alias("detections"),
            F.col("frp_mean_mw").cast("double").alias("frp_mean_mw"),
            F.col("frp_median_mw").cast("double").alias("frp_median_mw"),
            F.col("frp_p95_mw").cast("double").alias("frp_p95_mw"),
            F.col("frp_max_mw").cast("double").alias("frp_max_mw"),
            F.col("night_share").cast("double").alias("night_share"),
        )
        .orderBy("country_code", "year", "month")
    )
