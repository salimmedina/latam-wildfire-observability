# 02: Divisiones y puntos climáticos hasta bronze

**What to build:** La referencia geográfica versionada en el repo llega a landing como JSON y a bronze con `COPY INTO`. Este ticket fija el patrón de bronze que siguen las demás tablas.

**Blocked by:** 01 (Limpiar el repo y dejar un solo entorno)

**Status:** ready-for-agent

**Rama:** `feature/divisions-bronze`

Spec: `docs/specs/wildfire-pipeline.md`. Flujo de trabajo: `docs/agents/issue-tracker.md`.

- [ ] Landing tiene las 16 divisiones de Chile, con geometría y superficie, y sus 19 puntos climáticos
- [ ] Bronze se carga con `SELECT *` más `ingested_at` y `source_file`, sin escribir columnas a mano
- [ ] Repetir la carga no agrega filas ni sobrescribe archivos de landing
- [ ] `st_contains` ubica bien un punto conocido de Chile y deja fuera uno del océano, ejecutado en un notebook serverless
- [ ] Tests sin red de la escritura a landing

## Datos útiles

Comprobado en el warehouse, falta en notebooks: `st_contains(st_geomfromgeojson(geojson), st_point(lon, lat, 4326))`. Sin el SRID 4326 falla.
