# 03: Detecciones y registro de extracciones hasta bronze

**What to build:** Se descargan unos pocos días de FIRMS a landing como JSON, una línea por detección y con los valores como texto, y se cargan en bronze junto con el registro de extracciones.

**Blocked by:** 01 (Limpiar el repo y dejar un solo entorno)

**Status:** ready-for-agent

**Rama:** `feature/detections-bronze`

Spec: `docs/specs/wildfire-pipeline.md`. Flujo de trabajo: `docs/agents/issue-tracker.md`.

- [ ] El registro se escribe al terminar cada descarga: fuente, producto, fechas, cantidad de filas y archivo
- [ ] Un día sin detecciones queda registrado y no se vuelve a pedir
- [ ] Si la corrida se interrumpe, la siguiente pide solo lo que falta
- [ ] Los últimos 5 días se vuelven a pedir siempre; cada recarga crea otro archivo
- [ ] Una respuesta con error o encabezado inesperado no escribe archivo ni registro
- [ ] Bronze tiene detecciones y extracciones con `ingested_at` y `source_file`; repetir `COPY INTO` no agrega filas
- [ ] La clave de FIRMS se lee del secreto y no aparece en archivos, logs ni errores (con test)
- [ ] Tests sin red de lo anterior

## Datos útiles

FIRMS: máximo 5 días por petición y 5.000 transacciones cada 10 minutos. La clave va en la URL, así que ningún error puede mostrarla. Bbox de Chile: -76, -56, -66, -17. Secreto: scope `wildfire`, clave `firms_map_key`. NRT no trae `type`.

Fuera de este ticket: la carga de 2025-2026 completos (ticket 09).
