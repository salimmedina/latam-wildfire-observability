# 06: Clima hasta bronze

**What to build:** El clima diario de 2025 y 2026 para los 19 puntos de Chile queda en landing y en bronze, y usa el mismo registro de extracciones.

**Blocked by:** 02 (Divisiones y puntos climáticos hasta bronze), 03 (Detecciones y registro de extracciones hasta bronze)

**Status:** resolved

**Rama:** `feature/weather-bronze`

Spec: `docs/specs/wildfire-pipeline.md`. Flujo de trabajo: `docs/agents/issue-tracker.md`.

- [x] Una línea por punto, con la respuesta original más el identificador del punto
- [x] Las siete variables se piden ya calculadas por día; se elimina la descarga horaria
- [x] Se quitan el limitador y los lotes si la cuota los hace innecesarios
- [x] Si la corrida se interrumpe, la siguiente pide solo lo que falta
- [x] Los días que ERA5 aún no publica se vuelven a pedir; los nulos permanentes no se piden para siempre
- [x] Bronze tiene el clima con `ingested_at` y `source_file`; repetir la carga no agrega filas
- [x] Tests sin red de lo anterior

## Datos útiles

Variables: `temperature_2m_max`, `precipitation_sum`, `wind_speed_10m_max`, `wind_gusts_10m_max`, `et0_fao_evapotranspiration`, `relative_humidity_2m_min`, `vapour_pressure_deficit_max`. Día UTC.

Open-Meteo: 600 llamadas por minuto, 5.000 por hora y 10.000 por día. El backfill son unas 1.000. ERA5 llega con unos 5 días de retraso. La respuesta ajusta las coordenadas a su grilla y no trae nuestro identificador del punto.

## Comments

- Comprobado en Databricks el 2027-01-02: 19 puntos por 731 días (2025-01-01 a 2027-01-01), sin huecos. Solo son nulos los últimos 5 días, en los 19 puntos. La carga completa usó 9 peticiones; la siguiente corrida, 1. Repetir `COPY INTO` no agregó filas.
- Se vuelven a pedir los días que se descargaron con menos de 14 días de antigüedad (`weather_reload_days`). Después no se piden más, aunque sigan nulos.
- Los números se guardan como el texto que entregó la API, igual que en FIRMS. Así el tipo de cada columna no depende de si un archivo trae solo nulos.
- Para el 07: `daily` trae una lista por variable, en el orden de `daily.time`. Un punto y día aparece en varias extracciones: hay que elegir la de `extracted_at` más reciente, uniendo `extractions.file` con `weather.source_file`.
- La espera fija de 15 segundos entre peticiones reemplaza al limitador. Con más puntos que los de Chile hay que revisarla.
- Si se agregan puntos climáticos, sus días pasados no se piden solos: el registro es por día, no por punto.
- Detecciones, clima y registros se guardan en `<tabla>/<AAAA>/<MM>/` según el año y mes de `start` de la petición, para no dejar un volume plano —con la carga diaria se llega a más de mil archivos sueltos al año— y poder revisar o borrar por periodo; `divisions` sigue plano. `COPY INTO` necesita `FORMAT_OPTIONS ('recursiveFileLookup' = 'true')`: sin esa opción ignora las subcarpetas sin dar error (comprobado en Databricks; también funciona con archivos planos).
- Agrupar las extracciones de detecciones en un archivo por mes (y un archivo anual por año completo) reduce landing de unos 150 archivos de datos y otros tantos registros a unos 15 archivos de datos, y permite revisar o limpiar por mes sin perder los días realmente pedidos. En clima cada extracción sigue siendo una petición; los dos notebooks resumen `extracciones nuevas`.
