# Databricks notebook source
# MAGIC %md
# MAGIC # Preparación de Unity Catalog
# MAGIC Crea el catálogo, los esquemas y el volume de landing. Se puede ejecutar varias veces sin perder datos. Cada carga crea sus propias tablas.

# COMMAND ----------

import sys
from pathlib import Path

ROOT = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "sql" / "ddl").is_dir())
sys.path.insert(0, str(ROOT))

from src.utils.common import ddl_statements, load_config

catalog = load_config()["catalog"]

# COMMAND ----------

for statement in ddl_statements(catalog):
    spark.sql(statement)

# COMMAND ----------

schemas = [row[0] for row in spark.sql(f"SHOW SCHEMAS IN {catalog}").collect()]
volumes = [row.volume_name for row in spark.sql(f"SHOW VOLUMES IN {catalog}.bronze").collect()]
dbutils.notebook.exit(f"{catalog}: esquemas {sorted(schemas)}, volumes {volumes}")
