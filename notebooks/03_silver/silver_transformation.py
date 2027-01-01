# Databricks notebook source
# MAGIC %md
# MAGIC # Silver: detecciones limpias y clima diario
# MAGIC Procesa solo los días cuyo lote vigente cambió y reemplaza cada día completo.

# COMMAND ----------

import sys
from pathlib import Path

ROOT = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "sql" / "ddl").is_dir())
sys.path.insert(0, str(ROOT))

from itertools import groupby

from pyspark.sql import functions as F

from src.geography.divisions import assign_divisions, load_divisions
from src.silver.clean_detections import drop_invalid, flag_static_sources, static_sources
from src.silver.normalize_columns import normalize
from src.silver.remove_duplicates import current_batches, drop_duplicates, keep_current
from src.silver.weather_daily import daily_weather
from src.utils.common import load_config
from src.utils.tables import conform, overwrite

dbutils.widgets.dropdown("config", "dev", ["dev", "prod"])
config = load_config(dbutils.widgets.get("config"))
catalog = config["catalog"]

# COMMAND ----------

bronze = spark.table(f"{catalog}.bronze.firms_detections")
silver_table = f"{catalog}.silver.fire_detections"

overwrite(spark, static_sources(bronze), f"{catalog}.silver.static_sources")
static = spark.table(f"{catalog}.silver.static_sources")

# La máscara crece con cada entrega de SP: se actualiza también en lo ya cargado.
match = f"""EXISTS (SELECT 1 FROM {catalog}.silver.static_sources s
    WHERE s.cell_lat = floor(CAST(d.latitude AS DECIMAL(38,12)) * 100) AND s.cell_lon = floor(CAST(d.longitude AS DECIMAL(38,12)) * 100))"""
spark.sql(f"UPDATE {silver_table} d SET is_static_source = true WHERE NOT is_static_source AND {match}")
spark.sql(f"UPDATE {silver_table} d SET is_static_source = false WHERE is_static_source AND NOT {match}")

# COMMAND ----------

current = current_batches(spark.table(f"{catalog}.bronze.firms_ingestion_log"))
done = spark.table(silver_table).select("acq_date", "batch_id").distinct()
changed = sorted(r.acq_date for r in current.join(done, ["acq_date", "batch_id"], "left_anti").select("acq_date").collect())
divisions = load_divisions()

rows = 0
for month, days in groupby(changed, key=lambda d: (d.year, d.month)):
    days = list(days)
    month_current = current.where(F.col("acq_date").isin(days))
    clean = drop_duplicates(drop_invalid(normalize(keep_current(bronze, month_current))))
    located = assign_divisions(
        flag_static_sources(clean, static).toPandas(), divisions, countries=config["countries"]
    )
    condition = "acq_date IN (" + ", ".join(f"DATE'{d}'" for d in days) + ")"
    if len(located):
        frame = conform(spark, spark.createDataFrame(located), silver_table)
        frame.write.mode("overwrite").option("replaceWhere", condition).saveAsTable(silver_table)
    else:
        spark.sql(f"DELETE FROM {silver_table} WHERE {condition}")
    rows += len(located)

# COMMAND ----------

weather_table = f"{catalog}.silver.weather_daily"
points = spark.table(f"{catalog}.silver.weather_points").toPandas()
responses = spark.table(f"{catalog}.bronze.open_meteo_responses").join(
    spark.table(f"{catalog}.silver.weather_points").select("point_id"), "point_id", "left_semi"
)
watermark = spark.table(weather_table).agg(F.max("source_ingested_at")).first()[0]
if watermark:
    responses = responses.where(F.col("ingested_at") > F.lit(watermark))

weather_rows = 0
for load in responses.select("ingested_at").distinct().orderBy("ingested_at").collect():
    weather = daily_weather(responses.where(F.col("ingested_at") == F.lit(load.ingested_at)).toPandas(), points)
    if weather.empty:
        continue
    frame = spark.createDataFrame(weather).withColumn("source_ingested_at", F.lit(load.ingested_at))
    conform(spark, frame, weather_table).createOrReplaceTempView("new_weather")
    spark.sql(f"""
        MERGE INTO {weather_table} t USING new_weather s
        ON t.point_id = s.point_id AND t.weather_date = s.weather_date
        WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *
    """)
    weather_rows += len(weather)

dbutils.notebook.exit(f"{len(changed)} días, {rows} detecciones, {weather_rows} filas de clima")
