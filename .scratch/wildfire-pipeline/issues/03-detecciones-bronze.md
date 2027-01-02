# 03: Detecciones y registro de extracciones hasta bronze

**What to build:** Se descargan unos pocos días de FIRMS a landing como JSON, una línea por detección y con los valores como texto, y se cargan en bronze junto con el registro de extracciones.

**Blocked by:** 01 (Limpiar el repo y dejar un solo entorno)

**Status:** resolved

**Rama:** `feature/detections-bronze`

Spec: `docs/specs/wildfire-pipeline.md`. Flujo de trabajo: `docs/agents/issue-tracker.md`.

- [x] El registro se escribe al terminar cada descarga: fuente, producto, fechas, cantidad de filas y archivo
- [x] Un día sin detecciones queda registrado y no se vuelve a pedir
- [x] Si la corrida se interrumpe, la siguiente pide solo lo que falta
- [x] Los últimos 5 días se vuelven a pedir siempre; cada recarga crea otro archivo
- [x] Una respuesta con error o encabezado inesperado no escribe archivo ni registro
- [x] Bronze tiene detecciones y extracciones con `ingested_at` y `source_file`; repetir `COPY INTO` no agrega filas
- [x] La clave de FIRMS se lee del secreto y no aparece en archivos, logs ni errores (con test)
- [x] Tests sin red de lo anterior

## Datos útiles

FIRMS: máximo 5 días por petición y 5.000 transacciones cada 10 minutos. La clave va en la URL, así que ningún error puede mostrarla. Bbox de Chile: -76, -56, -66, -17. Secreto: scope `wildfire`, clave `firms_map_key`. NRT no trae `type`.

Fuera de este ticket: la carga de 2025-2026 completos (ticket 09).

## Comments

- `load_detections` se ejecutó en Databricks con 11 días: del 2025-01-01 al 03 (SP) y del 2026-12-25 al 2027-01-01 (NRT, tres veces). Cada repetición pidió solo los últimos 5 días. Repetir `COPY INTO` no agregó filas.
- Cada fila del registro coincide con las filas de su archivo en bronze, uniendo `extractions.file` con `detections.source_file`. Un archivo de detecciones sin registro es una descarga incompleta: silver debe ignorarlo.
- Se agregó `extracted_at` al registro. Silver lo necesita para elegir la extracción más reciente de cada día; `ingested_at` no sirve, porque varios archivos pueden cargarse a la vez.
- Un día descargado antes de terminar (UTC) no cuenta como cargado y se vuelve a pedir, aunque ya esté fuera de los últimos 5 días.
- La interrupción, los errores de FIRMS y la clave en logs y errores se comprobaron con tests sin red, no en Databricks. En las tablas no hay textos con forma de clave.
- Los últimos días se piden siempre, aunque ya tengan SP; antes se omitían.
