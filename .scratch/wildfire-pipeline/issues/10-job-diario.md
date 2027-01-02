# 10: Job diario

**What to build:** El pipeline completo corre solo cada día a las 09:00 de Chile y avisa por email si falla.

**Blocked by:** 07 (Clima en silver y en la tabla ancha), 09 (Carga completa y comparación con la versión anterior)

**Status:** ready-for-agent

**Rama:** `feature/daily-job`

Spec: `docs/specs/wildfire-pipeline.md`. Flujo de trabajo: `docs/agents/issue-tracker.md`.

- [ ] Las ramas de fuego y clima son independientes: gold se actualiza aunque falle el clima
- [ ] Si fallan los controles de calidad, gold no se actualiza
- [ ] Reintentos en las descargas y una sola corrida a la vez
- [ ] Corrida manual completa en verde, y otra con un fallo de clima provocado
- [ ] El job lee el código de `main`. Queda con el horario en pausa hasta el merge
- [ ] El email del usuario no queda escrito en el repo
- [ ] **Después del merge:** la carpeta Git del workspace apunta a `main`, se activa el horario y se comprueba la primera corrida automática
