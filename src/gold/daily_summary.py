"""Resumen diario de detecciones por división."""
from pyspark.sql import DataFrame, functions as F


def daily_summary(detections: DataFrame, divisions: DataFrame, days: DataFrame) -> DataFrame:
    """Detecciones diarias por división, con ceros para cada día ingerido."""
    active = detections.filter(
        ~F.coalesce(F.col("is_static_source"), F.lit(False))
    )
    totals = active.groupBy(
        "division_id", F.col("acq_date").alias("summary_date")
    ).agg(
        F.count(F.lit(1)).cast("long").alias("detections"),
        F.coalesce(F.sum("frp_mw"), F.lit(0.0)).cast("double").alias("frp_total_mw"),
    )
    grid = divisions.select(
        "division_id", "country_code", "country_name", "division_name"
    ).crossJoin(
        days.select(
            F.col("summary_date").cast("date").alias("summary_date"),
            F.coalesce(F.col("is_provisional"), F.lit(False))
            .cast("boolean")
            .alias("is_provisional"),
        )
    )
    joined = grid.join(totals, on=["division_id", "summary_date"], how="left")
    return joined.select(
        "summary_date",
        "country_code",
        "country_name",
        "division_id",
        "division_name",
        F.coalesce(F.col("detections"), F.lit(0).cast("long"))
        .cast("long")
        .alias("detections"),
        F.coalesce(F.col("frp_total_mw"), F.lit(0.0))
        .cast("double")
        .alias("frp_total_mw"),
        "is_provisional",
    )
