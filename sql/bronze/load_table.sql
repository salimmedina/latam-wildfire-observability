-- Patrón de bronze: la misma carga para todas las tablas. COPY INTO omite los archivos ya cargados.
CREATE TABLE IF NOT EXISTS ${catalog}.bronze.${table};

COPY INTO ${catalog}.bronze.${table}
FROM (
  SELECT *, current_timestamp() AS ingested_at, replace(_metadata.file_path, 'dbfs:', '') AS source_file
  FROM '/Volumes/${catalog}/bronze/landing/${table}'
)
FILEFORMAT = JSON
-- Sin recursiveFileLookup, COPY INTO ignora las subcarpetas sin dar error; también funciona con archivos planos (comprobado en Databricks).
FORMAT_OPTIONS ('recursiveFileLookup' = 'true')
COPY_OPTIONS ('mergeSchema' = 'true');
