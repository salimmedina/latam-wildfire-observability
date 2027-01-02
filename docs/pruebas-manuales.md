# Pruebas manuales en Databricks

Guía para que ejecutes tú mismo los notebooks y compruebes lo mismo que comprueba el coordinador: que las cargas de bronze funcionan y que repetirlas no duplica. La carga completa ya está hecha: 2025 vino del archivo anual de la NASA y desde 2026 hasta hoy de la API; el clima está completo. Silver y gold siguen pendientes (sección 4). Esta guía se actualiza con cada ticket que agrega o cambia notebooks.

Todo ocurre en el catálogo `latam_wildfire` del mismo workspace que usa el coordinador. Los archivos descargados (landing) viven en `/Volumes/latam_wildfire/bronze/landing/`, en carpetas `<tabla>/<AAAA>/<MM>/` (`divisions` queda plano). El porqué de cada decisión está en `docs/como-funciona.md`.

## Resumen

| Orden | Notebook | Campos | Si se repite |
|---|---|---|---|
| 1 | `notebooks/00_setup/create_unity_catalog` | — | Nada: todo es `IF NOT EXISTS` |
| 2 | `notebooks/01_bronze/load_divisions` | — | Nada: el archivo es el mismo y `COPY INTO` lo salta |
| 3 | `notebooks/01_bronze/load_detections` | `start_date`, `end_date`; vacíos = 2025-01-01 → hoy | Solo los últimos 5 días disponibles y lo que falte o ya tenga SP: 1-2 extracciones, filas nuevas |
| 4 | `notebooks/01_bronze/load_weather` | `start_date`, `end_date`; vacíos = 2025-01-01 → ayer | Los últimos ~13 días: 1 extracción de 19 filas |

Con la preparación de la sección 1 hecha, basta ejecutar los cuatro en ese orden: abrir, conectar, ejecutar todas las celdas y leer la línea del final.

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

Ejecuta en este orden: divisiones, detecciones, clima. Cada notebook descarga a landing, sube lo nuevo a bronze con `COPY INTO` y al final muestra una línea de resumen al pie del notebook. Los widgets se escriben arriba: pon el valor y pulsa Enter.

### 3.1 Divisiones: `notebooks/01_bronze/load_divisions`

**Qué hace.** Escribe en landing las 16 divisiones de Chile — nombre, superficie, geometría y sus 19 puntos climáticos — y las sube a `bronze.divisions`. Después se comprueba solo: 16 divisiones, 19 puntos, Santiago cae solo en `CL-RM` y un punto en medio del océano no cae en ninguna. Si una comprobación falla, el notebook termina con error y dice exactamente qué falló.

**Widgets.** No tiene.

**Al terminar muestra:** `latam_wildfire.bronze.divisions: 16 filas totales; divisions_<hash>.json: 16 divisiones, 19 puntos climáticos; Santiago en ['CL-RM'], océano en 0 divisiones`

**Qué esperar al repetir.** Exactamente lo mismo. El nombre del archivo es un hash del contenido: si la referencia geográfica del repo no cambió, no se escribe archivo nuevo y `COPY INTO` no tiene nada que cargar. Solo si la referencia cambia aparece un archivo nuevo (otro hash) y se suman 16 filas: bronze conserva las dos versiones a propósito.

**Comprobación:**

```sql
SELECT source_file, count(*) AS filas
FROM latam_wildfire.bronze.divisions
GROUP BY source_file;
```

Esperado: un solo archivo, con 16 filas. Después de repetir: sigue habiendo uno solo.

### 3.2 Detecciones: `notebooks/01_bronze/load_detections`

**Qué hace.** Trae las detecciones de VIIRS NOAA-20 de los días pendientes entre `start_date` y `end_date`, sin que descargues ni subas nada a mano. 2025 ya está cargado desde el archivo anual por país de la NASA: un solo archivo SP con las 25.195 detecciones del año, del 1 de enero al 31 de diciembre. Desde 2026 los días se piden a la API — como máximo 5 días por petición — y cada tramo continuo del mismo producto y mes se guarda en un solo archivo: un archivo por mes, con SP hasta el 2026-09-30 y NRT después. Si el archivo anual de un año aún no existe, ese año se pide por la API. Cada extracción deja su registro en `extractions`: producto, fechas, filas, archivo y momento; un tramo sin detecciones se registra igual (0 filas, sin archivo). Al final sube lo nuevo a `bronze.detections` y `bronze.extractions`.

**Widgets.** `start_date` y `end_date`, formato `YYYY-MM-DD`. Para probar, déjalos vacíos: desde 2025-01-01 hasta hoy, recortado al último día disponible en FIRMS.

**Al terminar muestra:** `extracciones nuevas N, filas detections X, filas extractions Y, archivos en landing Z`. N es de esta corrida; X e Y son los totales de cada tabla; Z son todos los archivos de landing, de cualquier tabla. La carga completa (primera corrida del 2 de enero de 2027) dejó 14 extracciones y 76.863 filas de detecciones; entre detecciones y clima, 22 registros y 45 archivos en landing.

**Qué esperar al repetir.** `extracciones nuevas 1`, o 2 si los últimos 5 días disponibles cruzan de mes: la carga completa ya está hecha, así que solo se re-piden esos días, más los que falten o que, estando en NRT, ya tengan su SP disponible. Cada extracción nueva suma su archivo de datos, sus filas en `bronze.detections`, +1 registro y +2 archivos en landing. Dos aclaraciones sobre las cifras: incluyen detecciones en zonas de países vecinos, porque el rectángulo de la API es más ancho que Chile, y así quedarán hasta que silver las descarte (ticket 04); y crecen con los días nuevos y con cada repetición, a propósito.

**Comprobación:**

```sql
SELECT acq_date, count(*) AS detecciones, count(DISTINCT source_file) AS archivos
FROM latam_wildfire.bronze.detections
GROUP BY acq_date
ORDER BY acq_date;
```

Esperado: cada día en el archivo de su mes; tras repetir, los días recargados aparecen en dos. `acq_date` es texto, pero ordena bien porque es ISO.

### 3.3 Clima: `notebooks/01_bronze/load_weather`

**Qué hace.** Pide a Open-Meteo el clima diario ERA5 de los 19 puntos, todos juntos en una petición por tramo de hasta 92 días; cada tramo es una extracción. El archivo JSON de landing trae una línea por punto con la respuesta tal cual: los números como texto y cada variable como una lista con un valor por día. El registro en `extractions` lleva `row_count` = 19: cuenta puntos, no días. Al final sube lo nuevo a `bronze.weather` y `bronze.extractions`. El clima está completo del 2025-01-01 al 2027-01-01, sin huecos; los últimos días llegan con valores vacíos hasta que ERA5 los publica.

**Widgets.** `start_date` y `end_date`, formato `YYYY-MM-DD`. Para probar, déjalos vacíos: desde 2025-01-01 hasta ayer (nunca pide el día en curso).

**Al terminar muestra:** `extracciones nuevas N, filas weather X, filas extractions Y, archivos en landing Z` (N de esta corrida, el resto totales). La carga completa dejó 8 extracciones y 152 filas (8 × 19).

**Qué esperar al repetir.** `extracciones nuevas 1`: un día solo cuenta como cargado cuando una descarga lo trajo con 14 días de antigüedad (`weather_reload_days`), porque ERA5 publica con unos 5 días de retraso, así que los últimos ~13 días se siguen pidiendo. Esa extracción suma un archivo de 19 líneas, +1 registro y +2 archivos en landing.

**Comprobación:**

```sql
SELECT source_file, count(*) AS filas
FROM latam_wildfire.bronze.weather
GROUP BY source_file
ORDER BY source_file;
```

Esperado: cada archivo con 19 filas. Tras repetir aparece un archivo nuevo, también con 19.

## 4. Silver, Gold y pipeline completo (pendiente)

No hay notebooks de silver ni gold todavía; cuando existan, esta sección dirá cómo ejecutarlos y qué comprobar. No inventes rutas: los tickets dicen qué vendrá.

- **Silver, detecciones** — pendiente, ticket 04 (`.scratch/wildfire-pipeline/issues/04-detecciones-silver.md`): una fila por detección vigente, con su división y las fuentes estáticas marcadas; descarta lo de fuera de Chile.
- **Gold, tabla diaria** — pendiente, ticket 05 (`.scratch/wildfire-pipeline/issues/05-gold-diaria.md`): una fila por día y división en `gold.wildfire_daily`.
- **Clima en silver y gold** — pendiente, ticket 07 (`.scratch/wildfire-pipeline/issues/07-clima-gold.md`): `silver.weather_daily` y el clima promediado por división en la tabla ancha.
- **Pipeline completo** — pendiente: controles de calidad (ticket 08), carga completa hasta gold y comparación con la versión anterior (ticket 09), job diario (ticket 10) y dashboards (tickets 11 y 12).

## 5. Qué significa que no se duplica

Bronze garantiza una cosa: un archivo no se carga dos veces, porque `COPY INTO` recuerda cuáles ya copió (`sql/bronze/load_table.sql`). Que una misma detección no aparezca dos veces en las cifras lo garantizará silver (ticket 04), que se quedará con la última versión de cada día. Mientras tanto, las filas se repiten a propósito:

- **Repetir `load_divisions` no agrega filas.** El archivo es el mismo (hash del contenido) y `COPY INTO` lo salta.
- **Repetir `load_detections` agrega filas por tres causas.** Los últimos 5 días disponibles se vuelven a pedir siempre, contados desde el `end_date` usado, también si es una fecha pasada; un día pedido antes de que terminara su UTC no cuenta como cargado y se vuelve a pedir; y un día cargado como NRT se vuelve a pedir cuando su SP ya está disponible. Cada descarga es un archivo nuevo, y un archivo nuevo son filas nuevas.
- **Repetir `load_weather` agrega filas.** Se vuelve a pedir lo descargado con menos de 14 días de antigüedad. El resto no se pide más, aunque haya llegado vacío: a los 14 días, un vacío es permanente.
- **Por eso la comprobación correcta no es «el total no cambia»**: el total de bronze crece a propósito. Lo que debe cumplirse es lo de la sección 6.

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

**(c) Ninguna fila sin registro de extracción.** Esperado: 0 filas. (Divisiones no entra: no viene de una API y no tiene registro.) Atraparía una descarga interrumpida después de escribir el archivo de datos pero antes del registro: el día se volvería a pedir y silver no usará ese archivo.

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

Esperado: 0 filas; la carga completa ya cubrió desde el 2025-01-01 hasta el último día pedido. Si aparece un día, esa fecha no se ha pedido todavía o algo falló.

**(e) Detecciones vigentes:** cada día contado solo desde la última extracción que lo cubre. Esa es la versión que heredará silver (ticket 04). La última extracción puede no tener archivo, si trajo 0 filas: el día queda sin detecciones, no con las de una versión vieja; el `struct` conserva ese null.

```sql
WITH por_dia AS (
  SELECT explode(sequence(to_date(start_date), to_date(end_date), interval 1 day)) AS dia,
         file, extracted_at
  FROM latam_wildfire.bronze.extractions
  WHERE source = 'firms'
),
vigente AS (
  SELECT dia, max_by(struct(file), extracted_at).file AS file
  FROM por_dia
  GROUP BY dia
)
SELECT count(*) AS detecciones_vigentes
FROM vigente v
JOIN latam_wildfire.bronze.detections d
  ON d.source_file = v.file
 AND to_date(d.acq_date) = v.dia;
```

Esperado: 76.863 tras la carga completa (2 de enero de 2027); entre dos corridas seguidas queda igual o casi igual, porque la NASA puede corregir los días recién recargados, y crece con los días nuevos. Incluye detecciones en zonas de países vecinos (el rectángulo de la API) hasta que silver las descarte. Un día puede no tener detecciones: 2025-06-16 y 2025-07-31, por ejemplo, no traen ninguna en el archivo anual. Para ver qué días cambiaron, cambia el `SELECT` final por `SELECT v.dia, count(*) AS detecciones ... GROUP BY v.dia ORDER BY v.dia`.

## 7. Si algo falla

- **`FIRMS disponibilidad: HTTP 403` (u otro error HTTP) al arrancar**: FIRMS rechazó el pedido; lo habitual es la clave. Vuelve a ejecutar y, si persiste, avisa al coordinador para revisar el secreto. No lo compruebes imprimiéndolo.
- **`FIRMS no tiene cobertura para YYYY-MM-DD`**: el rango pide un día que ni NRT ni SP cubren, por ejemplo un `start_date` muy antiguo. Usa un `start_date` posterior.
- **`FIRMS archivo anual YYYY: respuesta inesperada`, `sin detecciones` o `fechas fuera del año`**: el archivo anual del país vino mal; la corrida no escribe nada de ese año. Avísale al coordinador.
- **`FIRMS detecciones (...): respuesta inesperada` o `open-meteo: ...`**: la API contestó mal. El tramo de ese mes no se escribe ni se registra; vuelve a ejecutar y la corrida retoma donde quedó.
- **`extracciones nuevas 0` y nada cambia**: revisa los widgets. Con `start_date` posterior a `end_date` no se pide nada; en clima, un tramo ya descargado con antigüedad tampoco.
- **Error al leer la fecha del widget**: el formato es `YYYY-MM-DD`, sin hora.
- **`ModuleNotFoundError` (yaml, pandas, shapely)**: falta el Environment del paso 1.4 (versión 4 y el `requirements.txt`).
- **El notebook falla al arrancar buscando el repo**: se ejecutó fuera de la carpeta Git (paso 1.6).
- **Errores de red**: el cliente reintenta solo hasta 4 veces antes de fallar; si aun así falla, ejecuta de nuevo. Lo ya descargado no se vuelve a pedir.
