"""Resumen anual geográfico por división."""
from pyspark.sql import DataFrame, Window, functions as F


def geographic_summary(daily: DataFrame, divisions: DataFrame) -> DataFrame:
    """Detecciones anuales, densidad y ranking por división."""
    yearly = daily.groupBy(
        F.year("summary_date").cast("int").alias("year"),
        "division_id",
    ).agg(
        F.sum(F.coalesce(F.col("detections"), F.lit(0).cast("long")))
        .cast("long")
        .alias("detections"),
        F.sum(F.coalesce(F.col("frp_total_mw"), F.lit(0.0)))
        .cast("double")
        .alias("frp_total_mw"),
    )
    years = daily.select(
        F.year("summary_date").cast("int").alias("year")
    ).distinct()
    grid = divisions.select(
        "division_id",
        "country_code",
        "country_name",
        "division_name",
        "area_km2",
    ).crossJoin(years)
    combined = grid.join(yearly, on=["year", "division_id"], how="left").select(
        "year",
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
        "area_km2",
    )
    with_density = combined.withColumn(
        "detections_per_1000_km2",
        F.when(
            F.col("area_km2") > 0,
            F.col("detections").cast("double") * F.lit(1000.0) / F.col("area_km2"),
        )
        .otherwise(F.lit(None).cast("double"))
        .cast("double"),
    )
    rank_window = Window.partitionBy("year").orderBy(
        F.col("detections").desc(), F.col("division_id").asc()
    )
    ranked = with_density.withColumn(
        "rank_in_year", F.rank().over(rank_window).cast("int")
    )
    return ranked.select(
        "year",
        "country_code",
        "country_name",
        "division_id",
        "division_name",
        "detections",
        "frp_total_mw",
        "detections_per_1000_km2",
        "rank_in_year",
    ).orderBy("year", "rank_in_year", "division_id")
