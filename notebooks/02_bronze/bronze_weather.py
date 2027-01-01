# Databricks notebook source
# MAGIC %md
# MAGIC # Bronze: clima de Open-Meteo
# MAGIC Descarga ERA5 para los puntos y días que faltan, sin pasar la cuota diaria. El backfill completo tarda varios días y continúa donde quedó.

# COMMAND ----------

import sys
from pathlib import Path

ROOT = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "sql" / "ddl").is_dir())
sys.path.insert(0, str(ROOT))

import uuid
from datetime import datetime, timedelta, timezone

import pandas as pd

from src.bronze.load_bronze import append
from src.ingestion.open_meteo_api import fetch_weather, pending_ranges, plan_batches
from src.utils.api_client import ApiError
from src.utils.common import load_config

dbutils.widgets.dropdown("config", "dev", ["dev", "prod"])
config = load_config(dbutils.widgets.get("config"))
catalog = config["catalog"]

# COMMAND ----------

now = datetime.now(timezone.utc)
end = now.date() - timedelta(days=config["weather_lag_days"])
points = spark.table(f"{catalog}.silver.weather_points").toPandas()

# Un día cuenta como cargado solo si tiene todas las variables.
loaded = {
    (row.point_id, row.weather_date)
    for row in spark.table(f"{catalog}.silver.weather_daily").dropna().select("point_id", "weather_date").collect()
}
# Cuota ya usada hoy por corridas anteriores.
used = spark.sql(f"""
    SELECT coalesce(sum(greatest(1, (datediff(end_date, start_date) + 1) / 14)), 0) AS calls
    FROM {catalog}.bronze.open_meteo_responses WHERE to_date(ingested_at) = DATE'{now.date()}'
""").first().calls
budget = max(0.0, config["weather_daily_call_budget"] - float(used))
batches = plan_batches(pending_ranges(points, config["backfill_start"], end, loaded), budget)
print(f"{len(batches)} lotes con {budget:.0f} llamadas disponibles")

# COMMAND ----------

batch_id = str(uuid.uuid4())
GROUP = 20
stored, stopped = 0, ""
frames = []


def flush():
    global stored
    if frames:
        append(spark, pd.concat(frames, ignore_index=True).assign(batch_id=batch_id, ingested_at=now),
               f"{catalog}.bronze.open_meteo_responses")
        stored += sum(map(len, frames))
        frames.clear()


for batch in batches:
    try:
        frames.append(fetch_weather(batch["points"], batch["start_date"], batch["end_date"]))
    except ApiError as error:
        # El clima no debe frenar las detecciones: se guarda lo obtenido y se retoma mañana.
        stopped = f", detenido: {error}"
        break
    if len(frames) >= GROUP:
        flush()
flush()
dbutils.notebook.exit(f"{stored} respuestas de {len(batches)} lotes{stopped}")
