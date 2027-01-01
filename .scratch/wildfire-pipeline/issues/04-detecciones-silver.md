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
