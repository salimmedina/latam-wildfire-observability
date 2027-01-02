# 04: Detecciones limpias en silver

**What to build:** `silver.fire_detections` tiene una fila por detección vigente, con su división y con las fuentes estáticas marcadas. Se construye con `MERGE` en SQL y hereda las columnas de bronze.

**Blocked by:** 02 (Divisiones y puntos climáticos hasta bronze), 03 (Detecciones y registro de extracciones hasta bronze)

**Status:** ready-for-agent

**Rama:** `feature/detections-silver`

Spec: `docs/specs/wildfire-pipeline.md`. Flujo de trabajo: `docs/agents/issue-tracker.md`.

- [ ] Por cada día vale SP sobre NRT y luego la extracción más reciente, siempre el día completo
- [ ] Si la extracción vigente de un día está vacía, desaparecen las detecciones anteriores de ese día
- [ ] Se descartan confianza baja, duplicados y lo externo a Chile
- [ ] Cada detección tiene su división, asignada con las funciones geoespaciales de SQL
- [ ] Las fuentes estáticas se marcan, sin borrarlas, y con la misma regla para SP y NRT
- [ ] Solo se nombran las columnas que cambian de tipo o de nombre
- [ ] Repetir el `MERGE` sobre los mismos datos no cambia ninguna fila

## Datos útiles

Fuente estática: celda de 0,01° con alguna detección SP vigente de tipo 1 o 2. Para probar SP, NRT y una recarga bastan unos pocos días a ambos lados del 2026-10-01, cuando empieza NRT.

## Comments

- Del ticket 01: la asignación vieja en Python aceptaba también puntos a menos de 0,01° de la costa, salvo los que caían en tierra de otro país. Con `st_contains` solo, esas detecciones se pierden. Decidir aquí si se conserva esa tolerancia; si no, explicará parte de las diferencias del ticket 09. `data/latam_divisions.geojson` aún incluye `out_of_scope_land`, la tierra fuera de LATAM cercana al borde; si no se usa, se puede quitar junto con su generación.
- `acq_time` llega con ceros a la izquierda en el archivo anual de FIRMS (`0531`) y sin ellos en la API (`531`). Bronze lo guarda tal cual; en silver hay que unificarlo con ceros a la izquierda (por ejemplo `lpad(acq_time, 4, '0')`) antes de formar claves o comparar detecciones.
- El archivo anual de 2025 trae 3 detecciones de Isla de Pascua (longitud cerca de -109,3; división CL-VS), fuera del `bbox` de la API. Bronze las guarda; silver debe aplicar el mismo `bbox` a todas las detecciones para que 2025 y 2026 sean comparables.
