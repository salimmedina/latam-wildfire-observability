# Pruebas manuales en Databricks

Guía para que ejecutes tú mismo los notebooks y compruebes lo mismo que comprueba el coordinador: que las cargas de bronze funcionan y que repetirlas no duplica. Hoy están listos el setup y las tres cargas de bronze; silver y gold siguen pendientes (sección 4). Esta guía se actualiza con cada ticket que agrega o cambia notebooks.

Todo ocurre en el catálogo `latam_wildfire` del mismo workspace que usa el coordinador: las tablas ya traen lo cargado hasta hoy. Los archivos descargados (landing) viven en `/Volumes/latam_wildfire/bronze/landing/`, en carpetas `<tabla>/<AAAA>/<MM>/` (`divisions` queda plano). El porqué de cada decisión está en `docs/como-funciona.md`.

## 1. Preparación, una vez

1. Entra al workspace de Databricks y abre la carpeta Git **latam-wildfire-observability**, en `/Workspace/Users/<tu-usuario>/`.
2. Elige la rama: clic en el nombre de la rama, arriba en la barra de la carpeta → **`main`** (tras el merge; antes de él, la rama que quieras probar).
3. Abre el notebook y conéctalo: **Connect → Serverless**.
4. En la barra lateral derecha del notebook, abre **Environment**: elige la versión **4** y, en dependencias, agrega `-r /Workspace/Users/<tu-usuario>/latam-wildfire-observability/requirements.txt`. Es un paso por notebook; si pide reiniciar el entorno, acéptalo.
5. La clave de FIRMS ya está guardada como secreto: scope `wildfire`, clave `firms_map_key`. Los notebooks la leen solos. **No la imprimas ni la pegues en ninguna celda.**
6. Ejecuta los notebooks siempre desde la carpeta Git, sin copiarlos a otra carpeta: buscan el resto del repo subiendo carpetas desde donde están.

## 2. Setup: `notebooks/00_setup/create_unity_catalog`

1. Ábrelo y ejecuta todas las celdas.
2. Qué hace: crea el catálogo `latam_wildfire`, los esquemas `bronze`, `silver` y `gold`, y el volume de landing. Todo con `IF NOT EXISTS`: repetirlo no pierde nada.
3. Al terminar muestra: `latam_wildfire: esquemas ['bronze', 'gold', 'silver'], volumes ['landing']`
4. Segunda vez: el mismo texto; no cambia nada.

## 3. Bronze, en orden

Ejecuta en este orden: divisiones, detecciones, clima. Cada notebook descarga a landing, sube lo nuevo a bronze con `COPY INTO` y al final muestra una línea de resumen en un cuadro al pie del notebook. Los widgets se escriben arriba del notebook: pon el valor y pulsa Enter.

### 3.1 Divisiones: `notebooks/01_bronze/load_divisions`

**Qué hace.** Escribe en landing las 16 divisiones de Chile — nombre, superficie, geometría y sus 19 puntos climáticos — y las sube a `bronze.divisions`. Después se comprueba solo: 16 divisiones, 19 puntos, Santiago cae solo en `CL-RM` y un punto en medio del océano no cae en ninguna. Si una comprobación falla, el notebook termina con error y dice exactamente qué falló.

**Widgets.** No tiene.

**Al terminar muestra:** `latam_wildfire.bronze.divisions: 16 filas totales; divisions_<hash>.json: 16 divisiones, 19 puntos climáticos; Santiago en ['CL-RM'], océano en 0 divisiones`

**Qué esperar la 2ª vez.** Exactamente lo mismo. El nombre del archivo es un hash del contenido: si la referencia geográfica del repo no cambió, no se escribe archivo nuevo y `COPY INTO` no tiene nada que cargar. Solo si la referencia cambia aparece un archivo nuevo (otro hash) y se suman 16 filas: bronze conserva las dos versiones a propósito.

**Comprobación:**

```sql
SELECT source_file, count(*) AS filas
FROM latam_wildfire.bronze.divisions
GROUP BY source_file;
```

Esperado: un solo archivo, con 16 filas. Después de repetir: sigue habiendo uno solo.

### 3.2 Detecciones: `notebooks/01_bronze/load_detections`

**Qué hace.** Pide a NASA FIRMS las detecciones de VIIRS NOAA-20 para los días pendientes entre `start_date` y `end_date`: los que faltan del rango y los últimos 5 días. Descarga en lotes de hasta 5 días; cada lote es un archivo JSON en landing, una línea por detección, con los valores tal cual, como texto. Cada pedido deja su registro en `extractions`: producto, fechas, filas, archivo y momento. Un día sin detecciones también se registra (0 filas, sin archivo) para no volver a pedirlo. Al final sube lo nuevo a `bronze.detections` y `bronze.extractions`.

**Widgets.** `start_date` y `end_date`, formato `YYYY-MM-DD`:

- Los dos vacíos: desde 2025-01-01 hasta hoy, recortado al último día disponible en FIRMS. Ojo: eso es la carga completa (ticket 09), más de un centenar de pedidos; no la lances desde esta guía.
- Prueba corta: `start_date` `2026-12-15` y `end_date` `2026-12-24`, días aún no descargados. Ejecútala dos veces tal cual.

**Al terminar muestra:** `peticiones N, filas detections X, filas extractions Y, archivos en landing Z`. N cuenta solo esta corrida; X e Y son las filas totales de cada tabla; Z son todos los archivos de landing, de cualquier tabla. Con la prueba corta, la 1ª vez son `peticiones 2` (días 15-19 y 20-24, un archivo por petición).

**Qué esperar la 2ª vez.** `peticiones 1`: solo se vuelven a pedir los últimos 5 días contados desde el `end_date` usado, también si es una fecha pasada. Ese pedido agrega un archivo de datos nuevo (sus filas se suman a `bronze.detections`), +1 registro en `extractions` y +2 archivos en landing (el de datos y el registro). El resto no se pide: un día ya descargado cuenta como cargado si al descargarlo ya había terminado (UTC), y un día que solo está en NRT se vuelve a pedir únicamente cuando su SP está disponible.

**Comprobación:**

```sql
SELECT acq_date, count(*) AS detecciones, count(DISTINCT source_file) AS archivos
FROM latam_wildfire.bronze.detections
GROUP BY acq_date
ORDER BY acq_date;
```

Esperado: tras la 1ª corrida, cada día con su archivo; tras repetir, solo los días del tramo recargado (los últimos 5 desde `end_date`) suman un archivo más. `acq_date` es texto, pero ordena bien porque es ISO.

### 3.3 Clima: `notebooks/01_bronze/load_weather`

**Qué hace.** Pide a Open-Meteo el clima diario ERA5 de los 19 puntos, todos juntos en una sola petición por tramo de hasta 92 días. Cada tramo es un archivo JSON en landing, una línea por punto con la respuesta tal cual: los números como texto y cada variable como una lista con un valor por día. Cada petición deja su registro en `extractions` (`row_count` = 19: cuenta puntos, no días). Al final sube lo nuevo a `bronze.weather` y `bronze.extractions`. El clima ya está completo, del 2025-01-01 al 2027-01-01 sin huecos; los últimos días llegan con valores vacíos hasta que ERA5 los publica.

**Widgets.** `start_date` y `end_date`, formato `YYYY-MM-DD`:

- Los dos vacíos: desde 2025-01-01 hasta hoy, recortado a ayer (nunca pide el día en curso).
- Prueba de repetición: 1ª vez con `end_date` `2025-06-30` (start vacío); 2ª vez con los dos vacíos.

**Al terminar muestra:** `peticiones N, filas weather X, filas extractions Y, archivos en landing Z` (acumulados, como en detecciones).

**Qué esperar.** 1ª vez: `peticiones 0`, no cambia nada; ese tramo ya está cargado y se descargó con antigüedad. 2ª vez: `peticiones 1`; un día solo cuenta como cargado cuando una descarga lo trajo con 14 días de antigüedad (`weather_reload_days`), porque ERA5 publica con unos 5 días de retraso, así que los últimos ~13 días se siguen pidiendo. Esa petición agrega un archivo de 19 líneas, +1 registro y +2 archivos en landing.

**Comprobación:**

```sql
SELECT source_file, count(*) AS filas
FROM latam_wildfire.bronze.weather
GROUP BY source_file
ORDER BY source_file;
```

Esperado: cada archivo con 19 filas. Tras la 2ª prueba aparece un archivo nuevo, también con 19.

## 4. Silver, Gold y pipeline completo (pendiente)

No hay notebooks de silver ni gold todavía; cuando existan, esta sección dirá cómo ejecutarlos y qué comprobar. No inventes rutas: los tickets dicen qué vendrá.

- **Silver, detecciones** — pendiente, ticket 04 (`.scratch/wildfire-pipeline/issues/04-detecciones-silver.md`): una fila por detección vigente, con su división y las fuentes estáticas marcadas.
- **Gold, tabla diaria** — pendiente, ticket 05 (`.scratch/wildfire-pipeline/issues/05-gold-diaria.md`): una fila por día y división en `gold.wildfire_daily`.
- **Clima en silver y gold** — pendiente, ticket 07 (`.scratch/wildfire-pipeline/issues/07-clima-gold.md`): `silver.weather_daily` y el clima promediado por división en la tabla ancha.
- **Pipeline completo** — pendiente: controles de calidad (ticket 08), carga completa de 2025-2026 (ticket 09), job diario (ticket 10) y dashboards (tickets 11 y 12).

## 5. Qué significa que no se duplica

Bronze es la memoria de las descargas, no la cifra final. Esto es lo que hace el código (`sql/bronze/load_table.sql`, `src/ingestion/pending_days.py`, `detections.py`, `weather.py`, `extractions.py`):

- **Repetir `COPY INTO` no agrega filas: cada archivo se carga una vez.** La tabla recuerda qué archivos ya copió; repetir la celda no agrega nada.
- **Repetir `load_divisions` no agrega filas.** El archivo es el mismo (hash del contenido) y `COPY INTO` lo salta.
- **Repetir `load_detections` o `load_weather` SÍ agrega filas a bronze, a propósito.** Los días recientes se vuelven a pedir y cada descarga es un archivo nuevo; un archivo nuevo son filas nuevas.
  - En detecciones, los últimos 5 días (`reload_days`) se cuentan desde el `end_date` usado, también si es una fecha pasada. Lo demás no se repite (salvo un día pedido antes de que terminara su UTC, o con SP disponible y cargado solo en NRT: esos se vuelven a pedir).
  - En clima, se vuelve a pedir lo descargado con menos de 14 días de antigüedad (y lo que nunca se ha pedido); el resto no se pide más, aunque haya llegado vacío: a los 14 días, un vacío es permanente.
- **Silver (pendiente, ticket 04) se quedará con la última versión de cada día.** Las repeticiones de bronze no llegan a las cifras finales.
- **Por eso la comprobación correcta no es «el total no cambia».** El total de bronze crece a propósito. Lo que debe cumplirse es lo de la sección 6.

## 6. Consultas de comprobación de bronze

Ejecútalas en el editor de consultas SQL o en un notebook SQL vacío. Recuerda: los valores de FIRMS llegan como texto, fechas incluidas; donde se necesita fecha se convierten con `to_date`.

**(a) Cada extracción tiene en bronze las filas que dice su registro.** Esperado: 0 filas con diferencia.

```sql
SELECT e.product, e.start_date, e.end_date, e.row_count,
       count(d.source_file) AS filas_en_bronze
FROM latam_wildfire.bronze.extractions e
LEFT JOIN latam_wildfire.bronze.detections d
       ON d.source_file = e.file
WHERE e.source = 'firms'
GROUP BY e.file, e.product, e.start_date, e.end_date, e.row_count
HAVING e.row_count <> count(d.source_file);
```

```sql
SELECT e.start_date, e.end_date, e.row_count,
       count(w.source_file) AS filas_en_bronze
FROM latam_wildfire.bronze.extractions e
LEFT JOIN latam_wildfire.bronze.weather w
       ON w.source_file = e.file
WHERE e.source = 'open_meteo'
GROUP BY e.file, e.start_date, e.end_date, e.row_count
HAVING e.row_count <> count(w.source_file);
```

**(b) Ningún archivo cargado dos veces:** ninguna `source_file` con más de un `ingested_at`. Esperado: 0 filas.

```sql
SELECT 'detections' AS tabla, source_file,
       count(DISTINCT ingested_at) AS cargas
FROM latam_wildfire.bronze.detections
GROUP BY source_file
HAVING count(DISTINCT ingested_at) > 1
UNION ALL
SELECT 'weather', source_file,
       count(DISTINCT ingested_at)
FROM latam_wildfire.bronze.weather
GROUP BY source_file
HAVING count(DISTINCT ingested_at) > 1;
```

**(c) Ninguna fila sin registro de extracción.** Esperado: 0 filas. (Divisiones no entra: no viene de una API y no tiene registro.) Atraparía una descarga interrumpida después de escribir el archivo de datos pero antes del registro: el día se volvería a pedir y silver ignorará ese archivo cuando exista.

```sql
SELECT 'detections' AS tabla, d.source_file, count(*) AS filas
FROM latam_wildfire.bronze.detections d
LEFT JOIN latam_wildfire.bronze.extractions e
       ON e.file = d.source_file
WHERE e.file IS NULL
GROUP BY d.source_file
UNION ALL
SELECT 'weather', w.source_file, count(*)
FROM latam_wildfire.bronze.weather w
LEFT JOIN latam_wildfire.bronze.extractions e
       ON e.file = w.source_file
WHERE e.file IS NULL
GROUP BY w.source_file;
```

**(d) Días sin cubrir desde 2025-01-01**, según los rangos de `extractions` para `firms`: los días que ningún pedido ha incluido, del 2025-01-01 hasta el último día pedido.

```sql
WITH limite AS (
  SELECT max(to_date(end_date)) AS ultimo
  FROM latam_wildfire.bronze.extractions
  WHERE source = 'firms'
),
dias AS (
  SELECT explode(sequence(to_date('2025-01-01'), ultimo, interval 1 day)) AS dia
  FROM limite
),
cubiertos AS (
  SELECT DISTINCT explode(sequence(to_date(start_date), to_date(end_date), interval 1 day)) AS dia
  FROM latam_wildfire.bronze.extractions
  WHERE source = 'firms'
)
SELECT d.dia AS dia_sin_cubrir
FROM dias d
LEFT JOIN cubiertos c ON c.dia = d.dia
WHERE c.dia IS NULL
ORDER BY d.dia;
```

Esperado hoy: los días aún no descargados. De detecciones solo está cargada la muestra (fines de diciembre de 2026) y lo que añadan tus pruebas, así que son casi todos. Tras la carga completa (ticket 09): 0 filas.

**(e) Detecciones vigentes:** cada día contado solo desde la última extracción que lo trajo. Esa es la versión que heredará silver (ticket 04; hoy la más reciente coincide con la que manda, porque la SP llega meses después que la NRT).

```sql
WITH por_dia AS (
  SELECT explode(sequence(to_date(start_date), to_date(end_date), interval 1 day)) AS dia,
         file, extracted_at
  FROM latam_wildfire.bronze.extractions
  WHERE source = 'firms' AND file IS NOT NULL
),
vigente AS (
  SELECT dia, max_by(file, extracted_at) AS file
  FROM por_dia
  GROUP BY dia
)
SELECT count(*) AS detecciones_vigentes
FROM vigente v
JOIN latam_wildfire.bronze.detections d
  ON d.source_file = v.file
 AND to_date(d.acq_date) = v.dia;
```

Esperado: un número que entre dos corridas seguidas queda igual o casi igual; la NASA puede corregir o completar los días recién recargados. Hoy cuenta solo los días con muestra cargada. Tras la carga completa (ticket 09): [[DATO: total de detecciones vigentes de la carga completa]]. Para ver qué días cambiaron, cambia el `SELECT` final por `SELECT v.dia, count(*) AS detecciones ... GROUP BY v.dia ORDER BY v.dia`.

## 7. Si algo falla

- **`FIRMS disponibilidad: HTTP 403` (u otro error HTTP) al arrancar**: FIRMS rechazó el pedido; lo habitual es la clave. Vuelve a ejecutar y, si persiste, avisa al coordinador para revisar el secreto. No lo compruebes imprimiéndolo.
- **`FIRMS no tiene cobertura para YYYY-MM-DD`**: el rango pide un día que ni NRT ni SP cubren, por ejemplo un `start_date` muy antiguo. Usa un `start_date` posterior.
- **`FIRMS detecciones (...): respuesta inesperada` o `open-meteo: ...`**: la API contestó mal. No se escribió ningún archivo ni registro; vuelve a ejecutar y la corrida retoma donde quedó.
- **`peticiones 0` y nada cambia**: revisa los widgets. Con `start_date` posterior a `end_date` no se pide nada; en clima, un tramo ya descargado con antigüedad tampoco.
- **Error al leer la fecha del widget**: el formato es `YYYY-MM-DD`, sin hora.
- **`ModuleNotFoundError` (yaml, pandas, shapely)**: falta el Environment del paso 1.4 (versión 4 y el `requirements.txt`).
- **El notebook falla al arrancar buscando el repo**: se ejecutó fuera de la carpeta Git (paso 1.6).
- **Errores de red**: el cliente reintenta solo hasta 4 veces antes de fallar; si aun así falla, ejecuta de nuevo. Los días ya descargados no se vuelven a pedir.
