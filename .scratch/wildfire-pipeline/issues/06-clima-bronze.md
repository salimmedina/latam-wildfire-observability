# 06: Clima hasta bronze

**What to build:** El clima diario de 2025 y 2026 para los 19 puntos de Chile queda en landing y en bronze, y usa el mismo registro de extracciones.

**Blocked by:** 02 (Divisiones y puntos climáticos hasta bronze), 03 (Detecciones y registro de extracciones hasta bronze)

**Status:** ready-for-agent

**Rama:** `feature/weather-bronze`

Spec: `docs/specs/wildfire-pipeline.md`. Flujo de trabajo: `docs/agents/issue-tracker.md`.

- [ ] Una línea por punto, con la respuesta original más el identificador del punto
- [ ] Las siete variables se piden ya calculadas por día; se elimina la descarga horaria
- [ ] Se quitan el limitador y los lotes si la cuota los hace innecesarios
- [ ] Si la corrida se interrumpe, la siguiente pide solo lo que falta
- [ ] Los días que ERA5 aún no publica se vuelven a pedir; los nulos permanentes no se piden para siempre
- [ ] Bronze tiene el clima con `ingested_at` y `source_file`; repetir la carga no agrega filas
- [ ] Tests sin red de lo anterior

## Datos útiles

Variables: `temperature_2m_max`, `precipitation_sum`, `wind_speed_10m_max`, `wind_gusts_10m_max`, `et0_fao_evapotranspiration`, `relative_humidity_2m_min`, `vapour_pressure_deficit_max`. Día UTC.

Open-Meteo: 600 llamadas por minuto, 5.000 por hora y 10.000 por día. El backfill son unas 1.000. ERA5 llega con unos 5 días de retraso. La respuesta ajusta las coordenadas a su grilla y no trae nuestro identificador del punto.
