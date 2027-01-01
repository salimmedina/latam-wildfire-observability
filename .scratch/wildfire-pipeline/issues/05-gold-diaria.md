# 05: Tabla ancha diaria en gold

**What to build:** `gold.wildfire_daily` responde cuántas detecciones hubo por día y división. Es una sola tabla (ADR 0002) que se reemplaza completa.

**Blocked by:** 04 (Detecciones limpias en silver)

**Status:** ready-for-agent

**Rama:** `feature/gold-daily`

Spec: `docs/specs/wildfire-pipeline.md`. Flujo de trabajo: `docs/agents/issue-tracker.md`.

- [ ] Una fila por día y división, incluidos los días con cero detecciones
- [ ] Columnas: fecha, año, división, superficie, detecciones, detecciones nocturnas, FRP total y máxima, y si el día es provisional
- [ ] Las fuentes estáticas no se cuentan
- [ ] La suma de detecciones coincide con las no estáticas de silver
- [ ] Un día no descargado no aparece como cero
- [ ] Repetir la construcción da el mismo resultado
