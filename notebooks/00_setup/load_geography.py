# Databricks notebook source
# MAGIC %md
# MAGIC # Referencia geográfica
# MAGIC Carga divisiones y puntos climáticos desde `data/latam_divisions.geojson`. Solo hace falta repetirlo si cambia ese archivo.

# COMMAND ----------

import sys
from pathlib import Path

ROOT = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "sql" / "ddl").is_dir())
sys.path.insert(0, str(ROOT))

from src.geography.divisions import load_divisions, weather_points
from src.utils.common import load_config
from src.utils.tables import overwrite

dbutils.widgets.dropdown("config", "dev", ["dev", "prod"])
config = load_config(dbutils.widgets.get("config"))
catalog = config["catalog"]

# COMMAND ----------

divisions = load_divisions()
if config["countries"]:
    divisions = divisions[divisions["country_code"].isin(config["countries"])].reset_index(drop=True)
points = weather_points(divisions)

overwrite(spark, spark.createDataFrame(divisions.drop(columns="geometry")), f"{catalog}.silver.divisions")
overwrite(spark, spark.createDataFrame(points), f"{catalog}.silver.weather_points")
dbutils.notebook.exit(f"{len(divisions)} divisiones, {len(points)} puntos climáticos")
