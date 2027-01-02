# Spec: observabilidad de detecciones de fuego en Chile

Estado: aprobado (versión 2). Reemplaza el diseño inicial para toda LATAM. Vocabulario en `GLOSSARY.md`; decisiones en `docs/adr`.

## Problem Statement

Quiero saber si un año lleva más o menos actividad de fuego que otro en Chile, pero los datos de la NASA son píxeles sueltos, mezclan volcanes e industria, cambian de calidad con los meses y no dicen en qué división están. Además, quiero un proyecto que demuestre buenas prácticas de ingeniería de datos y que sea fácil de leer de principio a fin.

## Solution

Un pipeline diario en Databricks Free Edition con un flujo lineal: Python solo descarga a landing y SQL hace el resto. Cubre 2025, 2026 y 2027 en curso, y alimenta un dashboard con mapa, avance contra el año base, ranking y contexto climático. Empieza con Chile; crecer a LATAM dependerá del resultado.

```
APIs ─Python→ landing (JSON) ─COPY INTO→ bronze ─MERGE→ silver ─CTAS→ gold (OBT) → dashboard
```

## User Stories

1. Como analista, quiero ver las detecciones acumuladas de cada año a la misma fecha, para conocer su avance.
2. Como analista, quiero la diferencia absoluta y porcentual contra el año base, sin porcentaje cuando la base es menor que 50, para dimensionar el cambio sin engañarme.
3. Como analista, quiero un ranking de divisiones y su densidad por superficie, para encontrar dónde se concentra la actividad.
4. Como analista, quiero un mapa de detecciones, para ver su distribución.
5. Como analista, quiero la potencia radiativa (FRP) y la proporción nocturna, para distinguir cantidad de intensidad.
6. Como analista, quiero el clima junto a las detecciones, presentado como asociación, para no confundirlo con una causa.
7. Como analista, quiero que se señalen los días provisionales y las detecciones ambiguas, para saber qué cifras tomar con cuidado.
8. Como analista, quiero los mismos filtros en todos los años, para que la comparación sea justa.
9. Como analista, quiero que se incluyan los días con cero detecciones, para que las curvas sean correctas.
10. Como analista, quiero que las métricas digan "detecciones" y no "incendios", para no sobreinterpretarlas.
11. Como responsable, quiero conservar en landing lo que entregó cada API, para reconstruir todo sin volver a descargar.
12. Como responsable, quiero saber de qué archivo y de qué momento viene cada fila de bronze, para poder rastrearla.
13. Como responsable, quiero repetir cualquier paso sin duplicar ni perder datos, para recuperarme de un fallo sin miedo.
14. Como responsable, quiero que una corrida interrumpida continúe donde quedó, para no repetir descargas.
15. Como responsable, quiero que un fallo del clima no frene las detecciones, para mantener al día lo principal.
16. Como responsable, quiero que los controles de calidad detengan gold, para no mostrar una caída falsa.
17. Como responsable, quiero una carga diaria automática y un email si falla, para no vigilarla a mano.
18. Como desarrollador, quiero que cada capa herede las columnas de la anterior, para no mantener esquemas a mano.
19. Como desarrollador, quiero que la clave de FIRMS viva en un secreto y no aparezca en archivos ni logs, para no exponerla.
20. Como desarrollador, quiero que los tests corran en cada PR, para detectar regresiones.

## Implementation Decisions

- **Plataforma:** Databricks Free Edition, serverless y uso no comercial.
- **Entorno:** un solo catálogo, `latam_wildfire`, con esquemas `bronze`, `silver` y `gold`, y una sola configuración. Solo se carga Chile.
- **Fuentes:** VIIRS NOAA-20 de FIRMS (ADR 0001) y clima diario ERA5 de Open-Meteo, con día UTC en ambos.

### Landing

- Python solo llama a las APIs y escribe archivos JSON en un volume. No limpia ni calcula.
- **FIRMS:** una línea por detección. FIRMS entrega CSV; se pasa a JSON con los valores como texto, sin cambiarlos. Un año completo se descarga del archivo anual por país de la NASA (SP definitivo, recortado al país, sin clave) cuando el año está completo dentro del pedido, ningún día suyo está cargado (ni SP ni NRT) y la disponibilidad SP cubre el año: deja una extracción `VIIRS_NOAA20_SP` del 1 de enero al 31 de diciembre. Si el archivo anual da 404 se piden esos días a la API; otro error, encabezado distinto, archivo vacío o fechas fuera del año fallan sin escribir ni registrar nada. Los días de la API se juntan en memoria y se guarda una sola extracción (un archivo de datos y un registro) por tramo continuo de días del mismo producto y mismo mes calendario. Cada petición pide hasta 5 días y ninguna cruza de mes; SP y NRT nunca comparten archivo; días no contiguos del mismo mes van en extracciones separadas. Un tramo se escribe solo cuando todas sus peticiones terminaron bien y cada mes se guarda al completarse. Los `reload_days` más recientes de `end` siempre se piden a la API. El país del archivo anual sale de `config/pipeline.yml` (`firms_country`).
- **Open-Meteo:** una línea por punto climático, con la respuesta original más el identificador del punto. Las siete variables se piden ya calculadas por día.
- **Registro de extracciones:** al terminar cada extracción se escribe una línea con fuente, producto, fechas del tramo, cantidad total de filas y archivo. Permite distinguir un día vacío de uno no descargado y saber qué falta pedir.
- **Divisiones:** la referencia geográfica versionada en el repo, con sus puntos climáticos, también pasa por landing.
- **Orden:** detecciones, clima y registros de extracciones se guardan en `<tabla>/<AAAA>/<MM>/` según el año y mes de la fecha `start` de la extracción. En detecciones cada tramo de la API cae en un solo mes y el archivo anual empieza en enero de su año; en clima un tramo que cruza de mes queda en el mes en que empieza. `divisions` queda plano.
- Los archivos no se sobrescriben. Una recarga crea otro archivo.

### Bronze

- `COPY INTO` desde landing, con `SELECT *` más `ingested_at` y `source_file` y `recursiveFileLookup` para leer las subcarpetas. Omite los archivos ya cargados y solo agrega filas.
- Tablas: detecciones, clima, extracciones y divisiones.

### Silver

- `MERGE` con todo lo vigente de bronze: inserta, actualiza y borra lo que dejó de ser vigente. Las columnas se heredan y solo se nombran las que cambian de tipo o de nombre.
- **Detecciones:** una fila por detección. Por cada día vale SP sobre NRT y luego la extracción más reciente, siempre el día completo. Se descartan confianza baja, duplicados y lo externo a Chile.
- **División:** se asigna en SQL con las funciones geoespaciales de Databricks.
- **Fuentes estáticas:** celdas de 0,01° con alguna detección SP vigente de tipo 1 o 2. Se aplican igual a SP y NRT. Silver las marca y gold las excluye.
- **Clima:** una fila por punto climático y día.

### Gold

- Una sola tabla ancha (ADR 0002), `gold.wildfire_daily`, con una fila por día y división, incluidos los días con cero detecciones. Se reemplaza completa con `CREATE OR REPLACE TABLE ... AS SELECT`.
- Contiene fecha, año, división y superficie; detecciones, detecciones nocturnas, FRP total y máxima; clima promediado entre los puntos de la división; y si el día es provisional.
- El avance y los rankings son consultas sobre esa tabla. El 29 de febrero se compara con el 28 si el año base no es bisiesto. Un acumulado es provisional desde su primer día provisional.
- El mapa usa silver, porque necesita cada punto.

### Calidad y orquestación

- Antes de gold se comprueba: que no falten días, que silver coincida con las extracciones vigentes, que no haya duplicados y que fechas, coordenadas, división, FRP y día/noche sean válidos. Si algo falla, gold no cambia. El retraso del clima solo se informa.
- Job diario a las 09:00 de Chile con reintentos y email. Se recargan los últimos 5 días de detecciones. Las ramas de fuego y clima son independientes: gold se actualiza aunque falle el clima.

### Buenas prácticas que se demuestran

- **Idempotencia:** `COPY INTO`, `MERGE` y `CREATE OR REPLACE`.
- **ACID:** cada sentencia de Delta se aplica completa o no se aplica. La garantía es por tabla, no para todo el pipeline.
- **Trazabilidad e historial:** origen de cada fila, archivos originales y versiones de Delta.

## Testing Decisions

- Un buen test comprueba resultados observables, no la implementación.
- **Python:** pytest sin red, con respuestas simuladas: archivos escritos, días pendientes, archivo anual, agrupación mensual, errores y clave nunca expuesta.
- **SQL:** se prueba en Databricks, porque Spark local no reproduce `COPY INTO` ni todas las funciones usadas. Incluye repetir cada paso y comprobar que nada cambia. El CI solo cubre Python.
- **Comparación con la versión anterior:** para 2025-2026 dio 18.051 y 19.651 detecciones no estáticas. Toda diferencia debe explicarse antes de borrar `latam_wildfire_chile`.

## Out of Scope

- El resto de LATAM, hasta evaluar el resultado con Chile.
- Eventos de fuego, índice de riesgo, ML, superficie quemada y otros satélites.
- Alertas en tiempo real, uso comercial y causalidad entre clima y fuego.

## Further Notes

- El último trimestre de 2026 es provisional y puede cambiar cuando la NASA publique SP. Una fuente estática nueva solo se reconoce cuando llega su SP.
- **Antofagasta es ambigua:** sus detecciones se cuentan, pero el dashboard debe señalarlas con una nota. En 2025-2026, el 93 % de las no estáticas fue de día (70 % en el resto de Chile) y varias se repiten en los mismos puntos entre enero-marzo y en octubre. Parecen reflejos del sol, sin confirmar. No se filtran para no borrar fuegos reales.
- El backfill de clima son unas 1.000 llamadas, dentro de la cuota de un día.
- Al crecer a LATAM habrá que revisar la reconstrucción completa de silver y gold, la cuota del clima y las divisiones.
- Se eliminan el notebook de exploración, los documentos vacíos y los módulos que este diseño reemplaza.
