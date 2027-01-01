"""Contexto climático mensual junto a las detecciones."""
from pyspark.sql import DataFrame, functions as F


def weather_context(daily: DataFrame, weather: DataFrame) -> DataFrame:
    """Clima mensual por división y detecciones solo en días con clima."""
    point_days = weather.groupBy("division_id", "weather_date").agg(
        F.avg("temperature_max_c").cast("double").alias("temperature_max_c"),
        F.avg("precipitation_mm").cast("double").alias("precipitation_mm"),
        F.avg("wind_speed_max_kmh").cast("double").alias("wind_speed_max_kmh"),
        F.avg("relative_humidity_min_pct")
        .cast("double")
        .alias("relative_humidity_min_pct"),
        F.avg("vpd_max_kpa").cast("double").alias("vpd_max_kpa"),
        F.avg("et0_mm").cast("double").alias("et0_mm"),
    )
    monthly_weather = point_days.groupBy(
        "division_id",
        F.year("weather_date").cast("int").alias("year"),
        F.month("weather_date").cast("int").alias("month"),
    ).agg(
        F.countDistinct("weather_date").cast("long").alias("weather_days"),
        F.avg("temperature_max_c").cast("double").alias("temperature_max_mean_c"),
        F.sum("precipitation_mm").cast("double").alias("precipitation_total_mm"),
        F.avg("wind_speed_max_kmh").cast("double").alias("wind_speed_max_mean_kmh"),
        F.avg("relative_humidity_min_pct")
        .cast("double")
        .alias("relative_humidity_min_mean_pct"),
        F.avg("vpd_max_kpa").cast("double").alias("vpd_max_mean_kpa"),
        F.sum("et0_mm").cast("double").alias("et0_total_mm"),
    )
    weather_keys = point_days.select(
        "division_id", F.col("weather_date").alias("summary_date")
    )
    daily_detections = daily.select(
        "division_id",
        F.col("summary_date").cast("date").alias("summary_date"),
        F.coalesce(F.col("detections"), F.lit(0).cast("long"))
        .cast("long")
        .alias("detections"),
    )
    monthly_detections = (
        weather_keys.join(
            daily_detections, on=["division_id", "summary_date"], how="inner"
        )
        .groupBy(
            "division_id",
            F.year("summary_date").cast("int").alias("year"),
            F.month("summary_date").cast("int").alias("month"),
        )
        .agg(F.sum("detections").cast("long").alias("detections"))
    )
    metadata = daily.select(
        "division_id", "country_code", "country_name", "division_name"
    ).distinct()
    return (
        monthly_weather.join(
            monthly_detections, on=["division_id", "year", "month"], how="left"
        )
        .join(metadata, on="division_id", how="inner")
        .select(
            "country_code",
            "country_name",
            "division_id",
            "division_name",
            "year",
            "month",
            F.coalesce(F.col("detections"), F.lit(0).cast("long"))
            .cast("long")
            .alias("detections"),
            "weather_days",
            "temperature_max_mean_c",
            "precipitation_total_mm",
            "wind_speed_max_mean_kmh",
            "relative_humidity_min_mean_pct",
            "vpd_max_mean_kpa",
            "et0_total_mm",
        )
        .orderBy("country_code", "division_id", "year", "month")
    )
