# Databricks notebook source
# MAGIC %md
# MAGIC # Exploración de NASA FIRMS
# MAGIC Muestra la cobertura disponible y una muestra de detecciones. No escribe nada.

# COMMAND ----------

import sys
from pathlib import Path

ROOT = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "sql" / "ddl").is_dir())
sys.path.insert(0, str(ROOT))

from src.ingestion.nasa_firms_api import fetch_availability, fetch_detections
from src.utils.common import load_config

dbutils.widgets.dropdown("config", "dev", ["dev", "prod"])
config = load_config(dbutils.widgets.get("config"))
catalog = config["catalog"]

# COMMAND ----------

map_key = dbutils.secrets.get("wildfire", "firms_map_key")
availability = fetch_availability(map_key)
availability

# COMMAND ----------

product = "VIIRS_NOAA20_NRT"
last_day = availability[product][1]
display(fetch_detections(map_key, product, config["bbox"], last_day, last_day))
