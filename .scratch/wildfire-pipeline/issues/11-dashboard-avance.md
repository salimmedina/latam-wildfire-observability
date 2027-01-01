# 11: Dashboard: avance y ranking

**What to build:** Un dashboard de Databricks muestra si el año lleva más o menos detecciones que 2025 a la misma fecha y dónde se concentran.

**Blocked by:** 09 (Carga completa y comparación con la versión anterior)

**Status:** ready-for-agent

**Rama:** `feature/dashboard-progress`

Spec: `docs/specs/wildfire-pipeline.md`. Flujo de trabajo: `docs/agents/issue-tracker.md`.

- [ ] Curvas acumuladas por año y diferencia absoluta y porcentual contra 2025
- [ ] Sin porcentaje cuando la base es menor que 50
- [ ] El 29 de febrero se compara con el 28 si el año base no es bisiesto
- [ ] Un acumulado se señala como provisional desde su primer día provisional
- [ ] Ranking de divisiones por detecciones y por densidad, con FRP y proporción nocturna
- [ ] Los textos dicen "detecciones" y no "incendios"
- [ ] Las cifras coinciden con consultas directas a gold
- [ ] La definición del dashboard queda versionada en el repo
