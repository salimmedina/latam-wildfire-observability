# Databricks notebook source
# MAGIC %md
# MAGIC # Controles de calidad
# MAGIC Detiene el job antes de actualizar gold si silver no es confiable. El retraso del clima solo se informa.

# COMMAND ----------

import sys
from pathlib import Path

ROOT = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "sql" / "ddl").is_dir())
sys.path.insert(0, str(ROOT))

from datetime import datetime, timedelta, timezone

from src.quality.checks import run_checks
from src.utils.common import load_config

dbutils.widgets.dropdown("config", "dev", ["dev", "prod"])
config = load_config(dbutils.widgets.get("config"))
catalog = config["catalog"]

# COMMAND ----------

last_complete_day = datetime.now(timezone.utc).date() - timedelta(days=1)
results = run_checks(spark, catalog, config["backfill_start"], last_complete_day)
for check in results:
    print(f"{check.status:8} {check.name}: {check.detail}")

failed = [check for check in results if check.status == "FALLA"]
if failed:
    raise RuntimeError("Gold no se actualiza. " + "; ".join(f"{c.name}: {c.detail}" for c in failed))
dbutils.notebook.exit("; ".join(f"{c.name}: {c.detail}" for c in results))
