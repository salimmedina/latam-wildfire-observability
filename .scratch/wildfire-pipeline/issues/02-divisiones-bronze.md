# 02: Divisiones y puntos climáticos hasta bronze

**What to build:** La referencia geográfica versionada en el repo llega a landing como JSON y a bronze con `COPY INTO`. Este ticket fija el patrón de bronze que siguen las demás tablas.

**Blocked by:** 01 (Limpiar el repo y dejar un solo entorno)

**Status:** resolved

**Rama:** `feature/divisions-bronze`

Spec: `docs/specs/wildfire-pipeline.md`. Flujo de trabajo: `docs/agents/issue-tracker.md`.

- [x] Landing tiene las 16 divisiones de Chile, con geometría y superficie, y sus 19 puntos climáticos
- [x] Bronze se carga con `SELECT *` más `ingested_at` y `source_file`, sin escribir columnas a mano
- [x] Repetir la carga no agrega filas ni sobrescribe archivos de landing
- [x] `st_contains` ubica bien un punto conocido de Chile y deja fuera uno del océano, ejecutado en un notebook serverless
- [x] Tests sin red de la escritura a landing

## Datos útiles

Comprobado en el warehouse, falta en notebooks: `st_contains(st_geomfromgeojson(geojson), st_point(lon, lat, 4326))`. Sin el SRID 4326 falla.

## Comments

- `load_divisions` se ejecutó tres veces en Databricks: siempre 16 filas, 19 puntos climáticos y un solo archivo en landing. Santiago cae solo en `CL-RM` y el punto del océano en ninguna división, en un notebook serverless.
- Los puntos climáticos van dentro de cada división, en la columna `weather_points`, así basta una tabla. El ticket 06 puede leerlos de ahí.
- El nombre del archivo depende de su contenido: si cambia la referencia, se agrega otro archivo y bronze conserva las dos versiones. Quien lea la tabla debe usar la más reciente.
- Patrón de bronze para las demás tablas: `sql/bronze/load_table.sql`. Los archivos de landing se escriben con un nombre temporal y se renombran al terminar, para que una interrupción no deje uno a medias.
