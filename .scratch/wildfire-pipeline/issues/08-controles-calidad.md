# 08: Controles de calidad antes de gold

**What to build:** Si los datos están incompletos o son inválidos, el paso falla con un mensaje claro y gold conserva su última versión buena.

**Blocked by:** 05 (Tabla ancha diaria en gold)

**Status:** ready-for-agent

**Rama:** `feature/quality-checks`

Spec: `docs/specs/wildfire-pipeline.md`. Flujo de trabajo: `docs/agents/issue-tracker.md`.

- [ ] Detecta días faltantes, duplicados y diferencias entre silver y las extracciones vigentes
- [ ] Detecta fechas, coordenadas, división, FRP y día/noche inválidos, incluidos los nulos
- [ ] El retraso del clima se informa, pero no detiene gold
- [ ] Cada control se prueba provocando su fallo con datos de prueba, sin alterar las tablas reales
- [ ] Con un fallo provocado, gold no cambia
