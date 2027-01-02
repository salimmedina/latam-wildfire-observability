# 07: Clima en silver y en la tabla ancha

**What to build:** Cada día y división de gold muestra también su clima, para verlo junto a las detecciones como asociación y no como causa.

**Blocked by:** 05 (Tabla ancha diaria en gold), 06 (Clima hasta bronze)

**Status:** ready-for-agent

**Rama:** `feature/weather-gold`

Spec: `docs/specs/wildfire-pipeline.md`. Flujo de trabajo: `docs/agents/issue-tracker.md`.

- [ ] `silver.weather_daily` tiene una fila por punto climático y día, construida con `MERGE`
- [ ] Gold agrega las siete variables, promediadas entre los puntos de la división
- [ ] Si falta clima, la fila de gold se mantiene con sus detecciones y el clima en nulo
- [ ] Agregar el clima no cambia la cantidad de filas ni las detecciones de gold
- [ ] Repetir ambos pasos no cambia los resultados
