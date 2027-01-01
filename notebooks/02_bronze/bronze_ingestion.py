# Databricks notebook source
# MAGIC %md
# MAGIC # Bronze: detecciones de NASA FIRMS
# MAGIC Descarga los días que faltan, recarga los más recientes y vuelve a pedir en SP los que solo estaban en NRT.

# COMMAND ----------

import sys
from pathlib import Path

ROOT = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "sql" / "ddl").is_dir())
sys.path.insert(0, str(ROOT))

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pandas as pd

from src.bronze.load_bronze import append, detection_rows, log_rows
from src.ingestion.nasa_firms_api import fetch_availability, fetch_detections, plan_requests
from src.ingestion.pending_days import contiguous_ranges, pending_days
from src.utils.common import load_config

dbutils.widgets.dropdown("config", "dev", ["dev", "prod"])
config = load_config(dbutils.widgets.get("config"))
catalog = config["catalog"]

# COMMAND ----------

map_key = dbutils.secrets.get("wildfire", "firms_map_key")
availability = fetch_availability(map_key)
now = datetime.now(timezone.utc)
last_complete_day = now.date() - timedelta(days=1)

loaded = {
    (row.acq_date, row.product)
    for row in spark.table(f"{catalog}.bronze.firms_ingestion_log").select("acq_date", "product").distinct().collect()
}
days = pending_days(
    config["backfill_start"], last_complete_day, loaded, availability["VIIRS_NOAA20_SP"], config["reload_days"]
)
requests_to_make = [r for start, end in contiguous_ranges(days) for r in plan_requests(start, end, availability)]
print(f"{len(days)} días pendientes en {len(requests_to_make)} peticiones")

# COMMAND ----------

batch_id = str(uuid.uuid4())
landing = Path(f"/Volumes/{catalog}/bronze/landing/firms")
landing.mkdir(parents=True, exist_ok=True)


def download(request):
    product, start, end = request
    df = fetch_detections(map_key, product, config["bbox"], start, end)
    df.to_csv(landing / f"{product}_{start}_{end}_{batch_id}.csv.gz", index=False)
    return detection_rows(df, product, batch_id, now), log_rows(df, product, start, end, batch_id, now)


# Se guarda por grupos: si una petición falla, lo anterior queda cargado y la próxima corrida continúa.
GROUP = 8
total = 0
with ThreadPoolExecutor(4) as pool:
    for i in range(0, len(requests_to_make), GROUP):
        results = list(pool.map(download, requests_to_make[i : i + GROUP]))
        detections = pd.concat([r[0] for r in results if len(r[0])] or [results[0][0]], ignore_index=True)
        if len(detections):
            append(spark, detections, f"{catalog}.bronze.firms_detections")
        append(spark, pd.concat([r[1] for r in results], ignore_index=True), f"{catalog}.bronze.firms_ingestion_log")
        total += len(detections)

dbutils.notebook.exit(f"{len(days)} días, {total} detecciones")
