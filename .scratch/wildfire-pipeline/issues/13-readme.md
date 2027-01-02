# 13: README del proyecto

**What to build:** Una persona que llega al repo entiende en pocos minutos qué responde el proyecto, cómo está construido y qué resultados dio.

**Blocked by:** 10 (Job diario), 12 (Dashboard: mapa, clima y notas)

**Status:** ready-for-agent

**Rama:** `docs/readme`

Spec: `docs/specs/wildfire-pipeline.md`. Flujo de trabajo: `docs/agents/issue-tracker.md`.

- [ ] Propósito, diagrama del flujo, resultados principales y capturas del dashboard
- [ ] Decisiones y buenas prácticas demostradas: idempotencia, ACID por tabla, trazabilidad y controles de calidad
- [ ] Pasos para ejecutarlo desde cero, comprobados contra el repo
- [ ] Limitaciones: detecciones no son incendios, días provisionales, Antofagasta y solo Chile
- [ ] Atribución a NASA FIRMS, Open-Meteo y la fuente de las divisiones
- [ ] `docs/architecture.md` coincide con lo construido
- [ ] `docs/como-funciona.md` está completo y coincide con lo construido, y el README lo enlaza
- [ ] Sin claves, emails ni datos del workspace
