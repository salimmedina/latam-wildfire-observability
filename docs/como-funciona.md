# Cómo funciona

Este documento explica el proyecto para quien lo está construyendo: qué responde, por dónde van los datos y por qué está diseñado así. No hace falta abrir el código. Las reglas exactas están en el [spec](specs/wildfire-pipeline.md), el vocabulario en el [glosario](../GLOSSARY.md) y las decisiones grandes en los [ADR](adr/).

## 1. Qué responde

Una pregunta central: ¿lleva Chile más o menos actividad de fuego que en 2025, el año base, a esta misma fecha? Y tres que la acompañan: ¿dónde se concentra?, ¿qué intensidad tiene?, ¿con qué clima coincide? Para responderlas, el proyecto junta las detecciones de un satélite, la división donde caen y el clima de esa división. Todo corre en Databricks Free Edition: el código está en este repo y los datos en el catálogo `latam_wildfire`.

La advertencia primero: **una detección no es un incendio**. Una detección es un píxel donde el satélite vio calor. Un incendio grande produce cientos de detecciones, y también las producen volcanes, industria y quemas agrícolas. Por eso todas las cifras dicen "detecciones" y ninguna dice "incendios". Dos avisos más: las detecciones recientes son provisionales y pueden cambiar cuando la NASA las reemplace, y en Antofagasta hay detecciones que parecen reflejos del sol; se cuentan, pero hay que leerlas con cuidado.

## 2. Los conceptos

Las flechas del diagrama se leen como frases: "una extracción trae varias detecciones".

```mermaid
graph TD
    ext["Extracción"] -->|"trae varias"| det["Detección"]
    det -->|"cae en una"| div["División"]
    div -->|"tiene varios"| pt["Punto climático"]
    pt -->|"mide el"| ctx["Contexto climático"]
    ctx -->|"acompaña sin causar"| det
    est["Fuente estática"] -->|"produce"| det
    det -->|"puede ser"| prov["Detección provisional"]
    av["Avance"] -->|"acumula"| det
    av -->|"se compara con"| base["Año base (2025)"]
```

- **Detección**: un píxel en el que el satélite vio una anomalía térmica en un momento dado. Es la unidad de todo lo que se cuenta.
- **Extracción**: una descarga hecha a una API: las detecciones a la NASA, el clima a Open-Meteo. Qué producto y qué fechas cubrió, cuántas filas trajo y a qué archivo fue a parar. Es el recibo de cada descarga; en detecciones puede agrupar varias peticiones de hasta 5 días del mismo producto y mes, o ser el archivo anual de un país completo.
- **División**: la primera división administrativa del país. En Chile son 16: `CL-RM` (Santiago), `CL-LI` (O'Higgins), etc. Cada detección cae en una división o fuera de todas; lo de fuera se descarta.
- **Punto climático**: una ubicación fija dentro de una división donde se mide el clima. Una división extensa tiene varios; en Chile son 19 en total.
- **Contexto climático**: el clima de una división en un día. Se muestra junto a las detecciones como acompañante, nunca como causa.
- **Fuente estática**: un lugar que genera detecciones persistentes sin ser un fuego de vegetación, como un volcán o una planta industrial. Sus detecciones se marcan, no se borran, y gold no las cuenta.
- **Detección provisional**: la NASA publica cada detección dos veces: casi en tiempo real, como NRT (near real time), y meses después, como SP (standard product), su versión de calidad científica. Provisional es la detección que aún solo tiene su NRT; puede cambiar.
- **Año base**: el año contra el que se comparan los demás. Es 2025.
- **Avance**: las detecciones acumuladas desde el 1 de enero hasta una fecha, comparadas con las del año base a esa misma fecha. Si el acumulado del año base baja de 50, no se muestra porcentaje, porque engaña. Y el 29 de febrero se compara con el 28 si el año base no es bisiesto.

## 3. Por dónde van los datos

Python solo descarga y escribe archivos. SQL hace todo lo demás.

```mermaid
graph LR
    subgraph hecho["Ya construido"]
        firms["NASA FIRMS (detecciones)"]
        om["Open-Meteo (clima)"]
        ref["Divisiones (referencia del repo)"]
        land["Landing: JSON en un volume"]
        bronze["Bronze: tal cual, más ingested_at y source_file"]
    end
    subgraph falta["Pendiente"]
        silver["Silver: limpia y asigna división"]
        gold["Gold: una fila por día y división"]
        dash["Dashboard"]
    end
    firms -->|"Python descarga"| land
    om -->|"Python descarga"| land
    ref -->|"Python escribe"| land
    land -->|"COPY INTO"| bronze
    bronze -.->|"MERGE"| silver
    silver -.->|"CREATE OR REPLACE"| gold
    gold -.->|"consultas"| dash
```

- **Landing** es la primera parada: un *volume*, una carpeta de archivos dentro del catálogo de Databricks. Ahí Python guarda en JSON lo que entregó cada API, exactamente igual a como llegó. Los archivos nunca se sobrescriben: cada descarga crea uno nuevo. Detecciones, clima y registros se ordenan en carpetas `<tabla>/<AAAA>/<MM>/` según el año y mes en que empieza cada extracción —en detecciones cada tramo de la API cae en un solo mes y el archivo anual empieza en enero de su año; en clima un tramo que cruza de mes queda en el mes en que empieza—, para que el volume no quede plano —con la carga diaria se llega a más de mil archivos sueltos al año— y cada periodo se pueda revisar o limpiar por separado; `divisions/` queda plano porque es una sola referencia versionada.
- **Bronze** es ese mismo dato, ya consultable con SQL. Se carga con `COPY INTO`, la orden de Databricks que copia los archivos de landing a una tabla y recuerda cuáles ya copió; usa `recursiveFileLookup` para recorrer las subcarpetas. A cada fila solo se le suman dos columnas: `ingested_at`, el momento de la carga, y `source_file`, el archivo de donde salió.
- **Silver** (pendiente) limpiará y ubicará: elegirá la versión buena de cada día y asignará la división. Se construirá con `MERGE`, la orden que inserta lo nuevo, actualiza lo que cambió y borra lo que dejó de valer.
- **Gold** (pendiente) agregará: una sola tabla ancha, una fila por día y división, rehecha completa cada vez.

Para que landing no crezca con un archivo por cada petición de 5 días, las detecciones se reducen de dos formas. Un año completo se baja del archivo anual por país de la NASA (producto SP, sin clave) cuando el año está pedido entero, ningún día suyo está ya cargado y SP cubre el año completo: un solo archivo del 1 de enero al 31 de diciembre. Ese archivo viene recortado a Chile y puede traer detecciones fuera del `bbox` de la API, como 3 de Isla de Pascua en 2025; silver deberá aplicar el mismo `bbox` a todas las detecciones para que 2025 y 2026 sean comparables. Si ese archivo aún no existe (404), esos días se piden por la API; cualquier otro error, encabezado distinto, archivo vacío o fecha fuera del año detiene la corrida sin guardar ni registrar nada. Lo que viene de la API se junta en memoria y se guarda en una sola extracción —un archivo de datos y un registro— por tramo continuo de días del mismo producto y mismo mes calendario. Las peticiones piden hasta 5 días y ninguna cruza de mes; SP y NRT nunca comparten archivo; días no contiguos del mismo mes van en extracciones separadas. El tramo se escribe solo cuando todas sus peticiones terminaron bien; si una falla, ese mes no deja archivo ni registro y los meses anteriores quedan guardados. Los últimos 5 días siempre se vuelven a pedir a la API.

Cada extracción —detecciones o clima— deja su línea en el registro de extracciones; el archivo de datos solo se escribe si la respuesta trajo filas. La referencia de divisiones sigue el mismo camino, pero no viene de una API: Python la transforma en una línea JSON por división, con sus puntos climáticos, y la escribe en landing. La clave de FIRMS vive en un secreto de Databricks; no aparece en el repo ni en los logs.

## 4. Qué está hecho y qué falta

Los tickets viven en `.scratch/wildfire-pipeline/issues/`.

| Ticket | Qué deja listo | Estado |
|---|---|---|
| 01 | Un solo entorno: catálogo `latam_wildfire`, solo Chile | Hecho |
| 02 | Divisiones y puntos climáticos hasta bronze | Hecho |
| 03 | Detecciones y registro de extracciones hasta bronze | Hecho |
| 06 | Clima hasta bronze | Hecho |
| 04 | Detecciones limpias en silver | Pendiente |
| 05 | Tabla diaria en gold | Pendiente |
| 07 | Clima en silver y en la tabla ancha | Pendiente |
| 08 | Controles de calidad antes de gold | Pendiente |
| 09 | Carga completa de 2025-2026 y comparación con la versión anterior | Pendiente |
| 10 | Job diario | Pendiente |
| 11 | Dashboard: avance y ranking | Pendiente |
| 12 | Dashboard: mapa, clima y notas | Pendiente |
| 13 | README del proyecto | Pendiente |

Cuatro aclaraciones. Primera: el clima ya está completo en bronze — 19 puntos por 731 días, del 1 de enero de 2025 al 1 de enero de 2027, sin huecos; solo los últimos 5 días llegan vacíos, porque ERA5 tarda unos 5 en publicar —. Segunda: las detecciones siguen siendo una muestra de días cargados a mano; su carga completa es el ticket 09. Tercera: el clima va por su propia rama, independiente de las detecciones; si falla, gold se actualiza igual con lo que haya. Cuarta: el job diario (ticket 10) correrá todo el pipeline solo, cada día a las 09:00 de Chile, con reintentos y un email si falla.

## 5. Para qué existe cada tabla

Cuatro existen hoy. Las demás están en el plan.

### `bronze.detections` — la memoria de las descargas

- **Qué guarda**: cada detección que ha entregado FIRMS. Una fila por línea de cada archivo descargado, con los valores tal cual, como texto, más `ingested_at` y `source_file`. Un mismo día aparece varias veces si se pidió varias veces: es el historial, no un error.
- **De dónde sale**: de los archivos JSON de `landing/detections/<AAAA>/<MM>`, subidos con `COPY INTO`.
- **Quién la usa**: hoy, consultas de control para comprobar las cargas. El uso de verdad llega con silver, que elegirá de aquí la versión vigente de cada día.
- **Qué se rompería sin ella**: no se podría preguntar en SQL qué trajo cada descarga, ni comparar versiones de un mismo día, y silver no tendría fuente. Landing tendría los archivos, pero trabajar con ellos exigiría procesarlos a mano.

### `bronze.extractions` — el registro de las descargas

- **Qué guarda**: una fila por extracción: fuente, producto, fechas que cubre, cuántas filas trajo en total, a qué archivo y cuándo (`extracted_at`), más `ingested_at` y `source_file`.
- **De dónde sale**: la escribe Python al terminar cada extracción, en `landing/extractions/<AAAA>/<MM>`; su propio `COPY INTO` la sube a bronze.
- **Quién la usa**: Python relee estos registros (los archivos de landing, no la tabla) para calcular qué días faltan y no repetir descargas, tanto de detecciones como de clima. Silver los usará para elegir la versión más reciente de cada día y para ignorar descargas incompletas: un archivo de detecciones sin registro es una descarga que no terminó. Los controles de calidad (ticket 08) comprobarán que silver coincida con las extracciones vigentes.
- **Qué se rompería sin ella**: un día sin detecciones sería indistinguible de un día que nunca se pidió, no se sabría qué falta pedir, y con varias descargas de un mismo día no habría forma de saber cuál es la última. No guarda datos del proyecto: guarda la historia de las descargas, y sin esa historia el resto no se puede interpretar.

### `bronze.divisions` — el mapa de Chile

- **Qué guarda**: las 16 divisiones de Chile: identificador, país, nombre, superficie en km², su polígono en GeoJSON (un formato de geometrías en JSON) y su lista de puntos climáticos, 19 en total.
- **De dónde sale**: no de una API: de la referencia geográfica versionada en el repo (`data/latam_divisions.geojson`). Python la escribe en landing; si la referencia cambia, el archivo nuevo lleva otro nombre y bronze conserva las dos versiones. Hay que leer la más reciente.
- **Quién la usa**: silver (pendiente) para ubicar cada detección en su división con `st_contains`, la función SQL que prueba si un punto cae dentro de un polígono. Gold, para el nombre y la superficie: el ranking por densidad divide por ella. El clima (ticket 06), para saber en qué puntos medir.
- **Qué se rompería sin ella**: las detecciones serían puntos sueltos. Sin división no hay ranking, ni densidad, ni avance por división, ni clima por división.

### `bronze.weather` — el clima, tal cual llegó

- **Qué guarda**: una fila por punto climático en cada descarga, no un día por fila: el identificador del punto y la respuesta de Open-Meteo, con sus números como texto. El clima de los días pedidos viene en listas, una por variable, en el orden de `daily.time`; abrirlas en una fila por día será trabajo de silver. Más `ingested_at` y `source_file`.
- **De dónde sale**: Python pide a Open-Meteo el clima diario de los 19 puntos — una sola petición para todos, en tramos de hasta 92 días — y escribe una línea JSON por punto en `landing/weather/<AAAA>/<MM>`; su propio `COPY INTO` la sube a bronze.
- **Quién la usa**: hoy, consultas de control. Silver (ticket 07, pendiente) hará de aquí una fila por punto y día, con la extracción más reciente; gold promediará entre los puntos de cada división.
- **Qué se rompería sin ella**: no habría contexto climático. El dashboard saldría sin clima, y rehacerlo exigiría repetir el backfill completo, unas 1.000 llamadas.

Las siete variables, en palabras comunes: la temperatura máxima del día, la lluvia caída, el viento máximo, la ráfaga máxima, la evaporación (el agua que el suelo y las plantas pierden al aire), la humedad mínima y el momento más seco del aire (déficit de presión de vapor). Todas por día UTC.

### Las que vienen

- `silver.fire_detections` (ticket 04): una fila por detección vigente, con su división, sin confianza baja, sin duplicados, sin lo de fuera de Chile, y con las fuentes estáticas marcadas. El mapa del dashboard la usará, porque necesita cada punto.
- `silver.weather_daily` (ticket 07): una fila por punto climático y día, tomada de la extracción más reciente.
- `gold.wildfire_daily` (ticket 05): una fila por día y división, incluidos los días con cero detecciones: conteo, nocturnas, FRP (la potencia radiativa del fuego, su intensidad) total y máxima, clima promediado y marca de provisional. De aquí saldrán el avance y los rankings.

## 6. El recorrido de una detección real

Tomemos una detección de verdad: la que el satélite registró el 28 de diciembre de 2026 a las 17:53 UTC sobre un punto de O'Higgins (`CL-LI`). Vamos a seguirla desde el CSV de la NASA hasta lo que gold calculará con ella.

### La línea que entrega la NASA

FIRMS entrega CSV, una línea por detección. Esta es la nuestra, reconstruida a partir de los valores que quedaron en bronze: el CSV original no se conserva; de esa respuesta queda solo el JSON de landing, con esos mismos valores:

```
-34.1082,-70.45648,367,0.38,0.58,2026-12-28,1753,N20,VIIRS,h,2.0NRT,302.14,14.23,D
```

| Campo | Valor | Qué significa |
|---|---|---|
| `latitude`, `longitude` | -34.1082, -70.45648 | el centro del píxel; cae en la división de O'Higgins |
| `acq_date`, `acq_time` | 2026-12-28, 1753 | cuándo miró el satélite (17:53 UTC) |
| `satellite`, `instrument` | N20, VIIRS | NOAA-20, el único satélite del proyecto, y su sensor |
| `confidence` | h | confianza alta |
| `daynight` | D | de día |
| `bright_ti4`, `bright_ti5` | 367, 302.14 | temperaturas de brillo en dos bandas del sensor |
| `frp` | 14.23 | la potencia radiativa del fuego: su intensidad |
| `scan`, `track` | 0.38, 0.58 | el tamaño del píxel en cada dirección |
| `version` | 2.0NRT | la versión del dato; el sufijo dice el producto |
| `type` | — | NRT no trae esta columna |

### Python la guarda, sin tocarla

Python pide a FIRMS las detecciones dentro del rectángulo que cubre Chile y lee la respuesta como texto puro. Cada valor se guarda tal cual — `'-34.1082'`, `'14.23'`, con comillas — en una línea JSON por detección, dentro de `/Volumes/latam_wildfire/bronze/landing/detections/AAAA/MM/`. Hoy las respuestas se juntan en memoria y se guarda un solo archivo por tramo continuo de días del mismo producto y mismo mes: un tramo que cruza de mes se reparte en dos archivos, uno por mes. El nombre del archivo lleva el producto, las fechas que cubre el tramo y el momento de la descarga. Como el producto es NRT, que no trae `type`, Python la añade con valor null. Si una respuesta llegara con error o sin las columnas esperadas, el tramo de ese mes no se escribe.

### El recibo

Terminado el tramo, Python escribe una línea en `landing/extractions/<AAAA>/<MM>`: fuente `firms`, producto, fechas que cubre el tramo, cuántas filas trajo en total (la suma de sus peticiones), a qué archivo y el momento exacto de la descarga (`extracted_at`). Ese registro existe para que un día sin detecciones no se confunda con un día que nunca se pidió, y para que se sepa cuál versión de cada día es la más reciente. Un año completo descargado del archivo anual deja una sola extracción del 1 de enero al 31 de diciembre.

### Bronze

El notebook de carga ejecuta una carga por tabla: crea la tabla si no existe y `COPY INTO` copia a `bronze.detections` los archivos de landing que aún no conoce, añadiendo a cada fila `ingested_at` y `source_file`. Nada más: ni limpieza ni cálculos. La detección entra como texto, igual que venía.

### Por qué está tres veces

El 2 de enero de 2027, entre las 02:29 y las 02:36 UTC, la carga se ejecutó tres veces. La primera se lanzó con `start_date` en el 25 de diciembre y llegó hasta el 1 de enero, el último día con datos. En aquel momento Python guardaba una extracción por petición, así que, como FIRMS entrega como máximo 5 días por pedido, hizo dos peticiones, del 25 al 29 de diciembre y del 30 de diciembre al 1 de enero. Nuestra detección vino en la primera de las dos. Las corridas 2 y 3 no repitieron todo el tramo: pidieron solo los últimos 5 días disponibles, del 28 de diciembre al 1 de enero. El 28 de diciembre cae en tres descargas — la primera petición de la corrida 1 y las de las corridas 2 y 3 —, así que la misma detección viajó en tres archivos. Con la agrupación mensual actual, la corrida 1 habría dejado un archivo de diciembre (25 al 31) y otro de enero (día 1); la tabla conserva las cifras por petición de aquella carga. De la corrida 1 se muestra aquí solo la petición que la trajo:

| Corrida | Fechas pedidas | Filas | Pedida a (UTC) | Cargada a bronze (UTC) |
|---|---|---|---|---|
| 1 | 2026-12-25 → 2026-12-29 | 381 | 02:29:25 | 02:29:30 |
| 2 | 2026-12-28 → 2027-01-01 | 603 | 02:30:20 | 02:30:23 |
| 3 | 2026-12-28 → 2027-01-01 | 603 | 02:36:36 | 02:36:40 |

Hoy la detección es tres filas de bronze, idénticas salvo en `source_file` e `ingested_at`. No es un error: bronze es la memoria de todo lo que trajo cada descarga y no elige.

Aquí se ve para qué existe el registro. Las tres filas tienen su hora de carga, pero varios archivos pueden cargarse en un mismo `COPY INTO`, así que esa hora no ordena las descargas. El registro sí: cada archivo tiene su `extracted_at`, el momento del pedido. Cuando un día llega varias veces, el registro dice cuál versión es la última.

### Qué le pasará en silver (aún no existe)

Silver construirá una fila por detección vigente. Para el 28 de diciembre de 2026 solo hay NRT (la SP tarda meses), así que, de las extracciones que cubren el día completo, elegirá la más reciente: la tercera, pedida a las 02:36. De las tres copias de bronze sobrevive una; las otras dos no se borran, solo no se eligen.

A esta detección le pasará lo siguiente: las columnas que lo necesiten cambiarán de tipo (la latitud dejará de ser texto); su confianza es alta, así que no se descarta; cae dentro de una división de Chile, así que tampoco (el rectángulo de descarga es más ancho que el país, y lo que cae en mar o en un vecino se descarta); y silver le asignará su división, `CL-LI`. Como viene de NRT, será provisional. ¿Es una fuente estática? Aún no se sabe: silver marcará las celdas de 0,01° que tengan alguna detección SP de tipo 1 o 2 (volcán activo u otra fuente estática), y este punto todavía no tiene SP. Si resultara estática, quedará marcada, no borrada.

### Qué le pasará en gold (aún no existe)

Gold agregará una fila por día y división. Para el 28 de diciembre de 2026 en O'Higgins, esta detección aportará: 1 al conteo del día (si no resulta estática), 0 a las nocturnas (es diurna), 14.23 al FRP total y una candidata a FRP máximo. El día quedará marcado como provisional, y con él el acumulado del año: un acumulado es provisional desde su primer día provisional.

Sobre esa tabla se calculará el avance: las detecciones de 2026 hasta el 28 de diciembre contra las de 2025 hasta el mismo día. Los días sin detecciones también tendrán fila (un cero es un dato); los días nunca descargados, no. El mapa, en cambio, usará silver, porque necesita cada punto.

## 7. Por qué se decidió así

**¿Bronze limpia o transforma? Ni lo uno ni lo otro.** A cada fila solo se le añaden `ingested_at` y `source_file`. Los valores siguen tal cual, como texto, como los entregó la API. Si una regla de limpieza resulta equivocada, el original sigue ahí y silver se rehace sin volver a descargar nada. Además, cada capa tiene un único trabajo — landing guarda, bronze deja consultable, silver limpia, gold agrega — y las columnas se heredan solas: bronze absorbe las columnas del archivo de landing, y si FIRMS cambia las suyas, lo único que hay que actualizar es la lista esperada en el cliente Python.

**Todo pasa por landing.** El archivo JSON es la evidencia de lo que entregó la API: con eso se reconstruye todo, sin volver a llamar. También uniformiza el camino: Python siempre escribe JSON y SQL siempre carga igual, venga la data de donde venga. Y separa responsabilidades: Python no conoce las tablas, así que si la carga SQL falla, la descarga ya está a salvo en el volume y la próxima corrida la carga.

**Menos archivos en landing.** Un backfill de detecciones por la API dejaría unos 150 archivos de datos y otros tantos registros si cada petición de 5 días guardara los suyos (731 días, de a 5); con el archivo anual y la agrupación por mes son unos 15 archivos de datos. Por eso los años completos se bajan del archivo anual por país de la NASA (SP, sin clave, recortado a Chile), y lo que viene de la API se agrupa en un archivo por mes y producto. El registro conserva las fechas realmente pedidas, la suma de filas de todas las peticiones del tramo y su `extracted_at`; un fallo a mitad de tramo no deja archivo ni registro de ese mes. Así landing se puede revisar o limpiar por mes sin perder qué días se pidieron ni cuántas filas trajeron.

**Los últimos 5 días se vuelven a pedir.** Lo reciente es lo que más cambia: NRT sale casi en tiempo real y SP llega meses después, y mientras tanto un día puede recibir detecciones que faltaban. Volver a pedir es barato: cada pedido crea un archivo nuevo, `COPY INTO` no duplica y silver se queda con la última versión. De hecho, un día pedido antes de que ese día termine en UTC ni siquiera cuenta como cargado, porque pudo quedar incompleto. Esos días siempre se piden a la API, aunque el año se haya bajado completo del archivo anual.

**El clima vuelve a pedir los últimos 14 días.** La base del clima, ERA5, publica con unos 5 días de retraso, así que los días más recientes llegan vacíos. Por eso el clima no cuenta como cargado hasta que una descarga lo trae con 14 días de antigüedad: hasta entonces se vuelve a pedir, y cuando ERA5 publica, la corrida siguiente trae los valores. Después ya no se pide más, aunque siga vacío: un vacío que a los 14 días sigue ahí es permanente, y volver a pedirlo no traería nada. Y es barato: la carga completa de dos años fueron 9 peticiones, porque cada una trae los 19 puntos juntos, y la corrida siguiente pidió solo 1.

**Los números se guardan como texto.** Igual que las detecciones: lo que entrega la API se guarda tal cual, como texto, y la conversión a números la hará silver. La razón práctica: con los números como texto, el tipo de cada columna es siempre el mismo; guardados como números, una descarga con solo nulos en una variable podría dejar esa columna sin tipo.

**Primero los datos, después el registro.** El registro es el comprobante de una descarga terminada. Si se escribiera primero y la corrida se interrumpiera, quedaría un registro apuntando a datos que no existen. Como está hecho, una interrupción deja a lo sumo un archivo de datos sin registro: eso marca la descarga como incompleta, silver la ignorará y el día se volverá a pedir.

**Repetir un paso no duplica.** La descarga crea archivos nuevos (landing crece, a propósito); `COPY INTO` salta lo ya cargado; `MERGE` empareja por clave y actualiza en vez de insertar otra vez; `CREATE OR REPLACE` rehace gold completa. Y cada sentencia SQL se aplica entera o no se aplica. Repetir cualquier paso deja todo igual: por eso una corrida interrumpida se puede retomar sin miedo.

**Un solo satélite (ADR 0001).** Comparar años exige medir siempre con la misma regla. Sumar satélites cuenta el mismo fuego varias veces, y la alternativa habitual, S-NPP, termina el 2 de noviembre de 2026, lo que haría caer el total de ese año sin motivo real. La columna `satellite` se conserva para poder incorporar otros satélites sin mezclarlos en la comparación.

**Una sola tabla ancha en gold (ADR 0002).** Todas las preguntas del dashboard se responden con la misma unidad — una fila por día y división —; el volumen es pequeño y una sola tabla se actualiza en una sola transacción. El precio: los nombres de división se repiten en cada fila, y desde gold no se pueden calcular medianas de FRP; para eso está silver.

## 8. Cómo verlo en Databricks

Si quieres ejecutar las cargas tú mismo y comprobarlas paso a paso, sigue la guía de [pruebas manuales](pruebas-manuales.md).

Dónde está todo:

- Catálogo `latam_wildfire`. En el esquema `bronze`: `detections`, `extractions`, `divisions` y `weather`. Los esquemas `silver` y `gold` ya existen, sin tablas.
- Volume de landing: `/Volumes/latam_wildfire/bronze/landing`, con `detections/<AAAA>/<MM>/`, `extractions/<AAAA>/<MM>/` y `weather/<AAAA>/<MM>/`, y `divisions/` plano.
- Las cargas se ejecutan con los notebooks de `notebooks/01_bronze/`.

Cuatro consultas útiles sobre detecciones y divisiones. Recuerda que los valores llegan como texto: se comparan con comillas.

```sql
-- Qué se ha descargado (el registro de extracciones)
SELECT product, start_date, end_date, row_count, extracted_at
FROM latam_wildfire.bronze.extractions
ORDER BY extracted_at;
```

```sql
-- Las tres copias de la detección del recorrido
SELECT source_file, ingested_at
FROM latam_wildfire.bronze.detections
WHERE acq_date = '2026-12-28' AND acq_time = '1753'
  AND latitude = '-34.1082' AND longitude = '-70.45648';
```

```sql
-- Detecciones por día y cuántos archivos las respaldan
SELECT acq_date, count(*) AS detecciones, count(DISTINCT source_file) AS archivos
FROM latam_wildfire.bronze.detections
GROUP BY acq_date
ORDER BY acq_date;
```

```sql
-- Las divisiones y sus puntos climáticos
SELECT division_id, division_name, area_km2, size(weather_points) AS puntos
FROM latam_wildfire.bronze.divisions
ORDER BY division_id;
```

Si algún día conviven dos versiones de la referencia de divisiones, quédate con el `source_file` del `ingested_at` más reciente: el nombre del archivo es un hash del contenido, no una fecha.

Y dos sobre el clima. La primera despliega las listas de `daily` en filas normales, una por punto y día. Un punto y día puede salir repetido, porque cada descarga crea su archivo y bronze los guarda todos: la misma razón que las detecciones, y también la resolverá silver con la extracción más reciente.

```sql
-- El clima como tabla normal: una fila por punto y día
SELECT w.point_id, x.dia, x.temp_max, x.lluvia, x.viento_max
FROM latam_wildfire.bronze.weather w
LATERAL VIEW inline(arrays_zip(w.daily.time, w.daily.temperature_2m_max, w.daily.precipitation_sum, w.daily.wind_speed_10m_max)) x AS dia, temp_max, lluvia, viento_max
WHERE w.point_id = 'CL-RM-01'
ORDER BY x.dia DESC;
```

```sql
-- Qué clima se ha descargado
SELECT start_date, end_date, row_count, extracted_at
FROM latam_wildfire.bronze.extractions
WHERE source = 'open_meteo'
ORDER BY extracted_at;
```
