# Databricks notebook source
# MAGIC %md
# MAGIC # Carga de divisiones en bronze
# MAGIC Escribe las divisiones de Chile con sus puntos climáticos en landing y las carga en bronze con `COPY INTO`. Se puede repetir sin duplicar filas ni archivos.

# COMMAND ----------

import sys
from pathlib import Path

ROOT = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "sql" / "ddl").is_dir())
sys.path.insert(0, str(ROOT))

from src.geography.landing import write_divisions
from src.utils.common import load_config, sql_statements

config = load_config()
catalog = config["catalog"]
landing = f"/Volumes/{catalog}/bronze/landing"

# COMMAND ----------

source_file = write_divisions(landing, config["countries"])

# COMMAND ----------

for statement in sql_statements("sql/bronze/load_table.sql", catalog=catalog, table="divisions"):
    spark.sql(statement)

# COMMAND ----------

def check(condition, message):
    """Falla con un mensaje claro si la comprobación no se cumple."""
    if not condition:
        raise RuntimeError(message)


table = f"{catalog}.bronze.divisions"
source = str(source_file).replace("'", "''")

counts = spark.sql(f"""
    SELECT COUNT(*) AS divisions, COALESCE(SUM(size(weather_points)), 0) AS weather_points
    FROM {table}
    WHERE source_file = '{source}'
""").collect()[0]
check(
    counts.divisions == 16,
    f"Se esperaban 16 divisiones en {source_file} y hay {counts.divisions}",
)
check(
    counts.weather_points == 19,
    f"Se esperaban 19 puntos climáticos en {source_file} y hay {counts.weather_points}",
)

# El SRID 4326 es obligatorio en st_point: sin él st_contains falla.
santiago = [
    row.division_id
    for row in spark.sql(f"""
        SELECT division_id
        FROM {table}
        WHERE source_file = '{source}'
          AND st_contains(st_geomfromgeojson(geojson), st_point(-70.65, -33.45, 4326))
        ORDER BY division_id
    """).collect()
]
check(
    santiago == ["CL-RM"],
    f"Santiago debería caer solo en CL-RM y cayó en {santiago}",
)

ocean = [
    row.division_id
    for row in spark.sql(f"""
        SELECT division_id
        FROM {table}
        WHERE source_file = '{source}'
          AND st_contains(st_geomfromgeojson(geojson), st_point(-75.0, -33.0, 4326))
    """).collect()
]
check(
    not ocean,
    f"El punto del océano no debería caer en ninguna división y cayó en {ocean}",
)

total = spark.sql(f"SELECT COUNT(*) AS total FROM {table}").collect()[0].total
dbutils.notebook.exit(
    f"{table}: {total} filas totales; {Path(source_file).name}: "
    f"{counts.divisions} divisiones, {counts.weather_points} puntos climáticos; "
    f"Santiago en {santiago}, océano en {len(ocean)} divisiones"
)
