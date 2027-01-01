# Databricks notebook source
# MAGIC %md
# MAGIC # Preparación de Unity Catalog
# MAGIC Crea el catálogo, los esquemas, el volume y las tablas de `sql/ddl`. Se puede ejecutar varias veces sin perder datos.

# COMMAND ----------

import sys
from pathlib import Path

ROOT = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "sql" / "ddl").is_dir())
sys.path.insert(0, str(ROOT))

from src.utils.common import ddl_statements, load_config

dbutils.widgets.dropdown("config", "dev", ["dev", "prod"])
catalog = load_config(dbutils.widgets.get("config"))["catalog"]

# COMMAND ----------

for statement in ddl_statements(catalog):
    spark.sql(statement)

# COMMAND ----------

display(spark.sql(
    f"SELECT table_schema, table_name, comment FROM {catalog}.information_schema.tables "
    "WHERE table_schema IN ('bronze', 'silver', 'gold') ORDER BY 1, 2"
))
