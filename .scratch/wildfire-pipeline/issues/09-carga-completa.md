# 09: Carga completa y comparación con la versión anterior

**What to build:** 2025 y 2026 quedan cargados completos hasta gold y se comprueba que el pipeline nuevo da resultados explicables frente al anterior.

**Blocked by:** 08 (Controles de calidad antes de gold)

**Status:** ready-for-agent

**Rama:** `feature/full-load`

Spec: `docs/specs/wildfire-pipeline.md`. Flujo de trabajo: `docs/agents/issue-tracker.md`.

- [ ] Detecciones de 2025 y 2026 cargadas sin días faltantes y con los controles de calidad aprobados
- [ ] Comparación de detecciones no estáticas por año y por división, guardada en un documento breve
- [ ] Toda diferencia con las cifras de control está explicada
- [ ] Una segunda corrida completa no cambia silver ni gold, salvo por los días recargados
- [ ] Solo después de lo anterior se borra `latam_wildfire_chile` (ya autorizado por el usuario)

## Datos útiles

Cifras de control, detecciones no estáticas:

| | 2025 | 2026 |
|---|---|---|
| Año completo | 18.051 | 19.651 |
| Hasta el 31 de enero | 1.055 | 4.232 |
| Hasta el 28 de febrero | 3.769 | 5.829 |
| Hasta el 30 de junio | 13.623 | 16.599 |

Estáticas: 3.439 y 2.829. Ranking 2026: La Araucanía 4.943, Biobío 4.800, Ñuble 3.887, Maule 2.162, Antofagasta 733. Desde octubre de 2026 los datos son provisionales y pueden haber cambiado.

## Comments

- El año 2025 viene del archivo anual por país de FIRMS (`viirs-jpss1_2025_Chile.csv`), con producto SP y recortado a Chile; la API usa el rectángulo del bbox. Trae 25.195 filas, las mismas 15 columnas que SP y `satellite` N20; del 1 al 3 de enero de 2025 coincide con la API dentro de Chile. El archivo anual de 2026 aún da 404, así que ese año se pide por la API. `acq_time` viene con ceros a la izquierda (`0531`), ver ticket 04.
- Carga completa de detecciones ya hecha en bronze: 76.863 filas del 2025-01-01 al 2027-01-02, 14 archivos en la primera corrida (2025 del archivo anual; SP hasta el 2026-09-30 y NRT después). El archivo anual coincidió con la API en los cinco días comparados.
