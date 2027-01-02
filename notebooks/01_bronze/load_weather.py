# Databricks notebook source
# MAGIC %md
# MAGIC # Carga de clima a bronze
# MAGIC Descarga el clima diario ERA5 de Open-Meteo a landing y lo carga en bronze junto con el registro de extracciones. Se puede ejecutar varias veces: los días recientes se vuelven a pedir y `COPY INTO` omite los archivos ya cargados.

# COMMAND ----------

import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "sql" / "ddl").is_dir())
sys.path.insert(0, str(ROOT))

from src.geography.divisions import load_divisions, weather_points
from src.ingestion.weather import download_weather
from src.utils.common import load_config, sql_statements

config = load_config()
catalog = config["catalog"]
landing = Path(f"/Volumes/{catalog}/bronze/landing")
tables = ("weather", "extractions")

dbutils.widgets.text("start_date", "")
dbutils.widgets.text("end_date", "")

# COMMAND ----------

start_text = dbutils.widgets.get("start_date").strip()
end_text = dbutils.widgets.get("end_date").strip()
start = date.fromisoformat(start_text) if start_text else config["backfill_start"]
end = date.fromisoformat(end_text) if end_text else datetime.now(timezone.utc).date()
divisions = load_divisions()
divisions = divisions[divisions["country_code"].isin(config["countries"])]
points = weather_points(divisions).to_dict("records")

records = download_weather(
    points, start, end, config["weather_reload_days"], landing
)

# COMMAND ----------

def load_table(table: str) -> None:
    for statement in sql_statements(
        "sql/bronze/load_table.sql", catalog=catalog, table=table
    ):
        spark.sql(statement)


for table in tables:
    if (landing / table).exists():
        load_table(table)

# COMMAND ----------

table_rows = {
    table: (
        spark.sql(f"SELECT count(*) FROM {catalog}.bronze.{table}").collect()[0][0]
        if spark.catalog.tableExists(f"{catalog}.bronze.{table}")
        else 0
    )
    for table in tables
}
landing_files = (
    sum(1 for path in landing.rglob("*") if path.is_file())
    if landing.exists()
    else 0
)
dbutils.notebook.exit(
    f"extracciones nuevas {len(records)}, filas weather {table_rows['weather']}, "
    f"filas extractions {table_rows['extractions']}, archivos en landing {landing_files}"
)
