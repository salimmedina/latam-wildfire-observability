# Databricks notebook source
# MAGIC %md
# MAGIC # Carga de detecciones a bronze
# MAGIC Descarga las detecciones de FIRMS a landing y las carga en bronze junto con el registro de extracciones. Se puede ejecutar varias veces: los últimos días se recargan y `COPY INTO` omite los archivos ya cargados.

# COMMAND ----------

import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "sql" / "ddl").is_dir())
sys.path.insert(0, str(ROOT))

from src.ingestion.detections import download_detections
from src.utils.common import load_config, sql_statements

config = load_config()
catalog = config["catalog"]
landing = Path(f"/Volumes/{catalog}/bronze/landing")

dbutils.widgets.text("start_date", "")
dbutils.widgets.text("end_date", "")

# COMMAND ----------

start_text = dbutils.widgets.get("start_date").strip()
end_text = dbutils.widgets.get("end_date").strip()
start = date.fromisoformat(start_text) if start_text else config["backfill_start"]
end = date.fromisoformat(end_text) if end_text else datetime.now(timezone.utc).date()
map_key = dbutils.secrets.get("wildfire", "firms_map_key")

records = download_detections(
    map_key, config["bbox"], start, end, config["reload_days"], landing
)

# COMMAND ----------

def load_table(table: str) -> None:
    for statement in sql_statements(
        "sql/bronze/load_table.sql", catalog=catalog, table=table
    ):
        spark.sql(statement)


detections_loaded = (landing / "detections").exists()
if detections_loaded:
    load_table("detections")
load_table("extractions")

# COMMAND ----------

detections_rows = (
    spark.sql(f"SELECT count(*) FROM {catalog}.bronze.detections").collect()[0][0]
    if detections_loaded
    else 0
)
extractions_rows = spark.sql(
    f"SELECT count(*) FROM {catalog}.bronze.extractions"
).collect()[0][0]
landing_files = (
    sum(1 for path in landing.rglob("*") if path.is_file())
    if landing.exists()
    else 0
)
dbutils.notebook.exit(
    f"peticiones {len(records)}, filas detections {detections_rows}, "
    f"filas extractions {extractions_rows}, archivos en landing {landing_files}"
)
