# Databricks notebook source
# MAGIC %md
# MAGIC # Gold: métricas del dashboard
# MAGIC Recalcula todas las tablas gold desde silver.

# COMMAND ----------

import sys
from pathlib import Path

ROOT = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "sql" / "ddl").is_dir())
sys.path.insert(0, str(ROOT))

from pyspark.sql import functions as F

from src.gold.daily_summary import daily_summary
from src.gold.fire_intensity import fire_intensity
from src.gold.geographic_summary import geographic_summary
from src.gold.weather_context import weather_context
from src.gold.yearly_progress import yearly_progress
from src.silver.remove_duplicates import current_batches
from src.utils.common import load_config
from src.utils.tables import overwrite

dbutils.widgets.dropdown("config", "dev", ["dev", "prod"])
config = load_config(dbutils.widgets.get("config"))
catalog = config["catalog"]

# COMMAND ----------

detections = spark.table(f"{catalog}.silver.fire_detections")
divisions = spark.table(f"{catalog}.silver.divisions")
weather = spark.table(f"{catalog}.silver.weather_daily")
days = current_batches(spark.table(f"{catalog}.bronze.firms_ingestion_log")).select(
    F.col("acq_date").alias("summary_date"), F.col("product").endswith("_NRT").alias("is_provisional")
)
gold = f"{catalog}.gold"

overwrite(spark, daily_summary(detections, divisions, days), f"{gold}.daily_summary")
daily = spark.table(f"{gold}.daily_summary")

overwrite(
    spark,
    yearly_progress(daily, config["base_year"], config["min_base_detections_for_pct"]),
    f"{gold}.yearly_progress",
)
overwrite(spark, fire_intensity(detections, divisions), f"{gold}.fire_intensity")
overwrite(spark, geographic_summary(daily, divisions), f"{gold}.geographic_summary")
overwrite(spark, weather_context(daily, weather), f"{gold}.weather_context")
dbutils.notebook.exit(", ".join(
    f"{t} {spark.table(f'{gold}.{t}').count()}"
    for t in ("daily_summary", "yearly_progress", "fire_intensity", "geographic_summary", "weather_context")
))
