"""Avance anual acumulado contra el año base."""
import calendar

from pyspark.sql import DataFrame, Window, functions as F


def _entity_days(daily: DataFrame) -> DataFrame:
    """Agrega detecciones por país y día, y agrega el total LATAM."""
    prepared = daily.select(
        "summary_date",
        "country_code",
        "country_name",
        F.coalesce(F.col("detections"), F.lit(0).cast("long"))
        .cast("long")
        .alias("detections"),
        F.coalesce(F.col("frp_total_mw"), F.lit(0.0))
        .cast("double")
        .alias("frp_total_mw"),
        F.coalesce(F.col("is_provisional"), F.lit(False))
        .cast("boolean")
        .alias("is_provisional"),
    )
    countries = prepared.groupBy("summary_date", "country_code", "country_name").agg(
        F.sum("detections").cast("long").alias("detections"),
        F.sum("frp_total_mw").cast("double").alias("frp_total_mw"),
        F.max(F.col("is_provisional").cast("int"))
        .cast("boolean")
        .alias("is_provisional"),
    )
    latam = (
        prepared.groupBy("summary_date")
        .agg(
            F.sum("detections").cast("long").alias("detections"),
            F.sum("frp_total_mw").cast("double").alias("frp_total_mw"),
            F.max(F.col("is_provisional").cast("int"))
            .cast("boolean")
            .alias("is_provisional"),
        )
        .withColumn("country_code", F.lit("LATAM"))
        .withColumn("country_name", F.lit("LATAM"))
        .select(
            "summary_date",
            "country_code",
            "country_name",
            "detections",
            "frp_total_mw",
            "is_provisional",
        )
    )
    return countries.select(
        "summary_date",
        "country_code",
        "country_name",
        "detections",
        "frp_total_mw",
        "is_provisional",
    ).unionByName(latam)


def yearly_progress(daily: DataFrame, base_year: int, min_base: int) -> DataFrame:
    """Acumulado desde el 1 de enero por país y LATAM frente al año base."""
    entity_days = _entity_days(daily).withColumn(
        "year", F.year("summary_date").cast("int")
    )
    year_window = Window.partitionBy("country_code", "year")
    complete_years = entity_days.withColumn(
        "_first_date", F.min("summary_date").over(year_window)
    ).filter((F.month("_first_date") == 1) & (F.dayofmonth("_first_date") == 1))
    cumulative_window = (
        Window.partitionBy("country_code", "year")
        .orderBy("summary_date")
        .rowsBetween(Window.unboundedPreceding, Window.currentRow)
    )
    cumulative = complete_years.select(
        "country_code",
        "country_name",
        "year",
        "summary_date",
        F.date_format("summary_date", "MM-dd").alias("month_day"),
        F.sum("detections")
        .over(cumulative_window)
        .cast("long")
        .alias("cumulative_detections"),
        F.sum("frp_total_mw")
        .over(cumulative_window)
        .cast("double")
        .alias("cumulative_frp_mw"),
        F.max(F.col("is_provisional").cast("int"))
        .over(cumulative_window)
        .cast("boolean")
        .alias("is_provisional"),
    )
    base_rows = cumulative.filter(
        F.col("year") == F.lit(int(base_year))
    ).select(
        F.col("country_code").alias("_base_country_code"),
        F.col("month_day").alias("_base_month_day"),
        F.col("cumulative_detections").alias("base_cumulative_detections"),
    )
    lookup_day = F.when(
        (F.col("month_day") == "02-29") & F.lit(not calendar.isleap(base_year)),
        F.lit("02-28"),
    ).otherwise(F.col("month_day"))
    joined = cumulative.withColumn("_lookup_month_day", lookup_day).join(
        base_rows,
        (F.col("country_code") == F.col("_base_country_code"))
        & (F.col("_lookup_month_day") == F.col("_base_month_day")),
        how="left",
    )
    base = F.col("base_cumulative_detections").cast("long")
    difference = (F.col("cumulative_detections") - base).cast("long")
    difference_pct = F.lit(100.0) * difference.cast("double") / base.cast("double")
    result = (
        joined.withColumn("base_cumulative_detections", base)
        .withColumn(
            "difference",
            F.when(base.isNotNull(), difference).otherwise(F.lit(None).cast("long")),
        )
        .withColumn(
            "difference_pct",
            F.when(
                base.isNotNull() & (base >= F.lit(int(min_base))) & (base != 0),
                difference_pct,
            ).otherwise(F.lit(None).cast("double")),
        )
    )
    return result.select(
        "country_code",
        "country_name",
        F.col("year").cast("int").alias("year"),
        "month_day",
        "summary_date",
        "cumulative_detections",
        "cumulative_frp_mw",
        "base_cumulative_detections",
        "difference",
        "difference_pct",
        "is_provisional",
    ).orderBy("country_code", "summary_date")
