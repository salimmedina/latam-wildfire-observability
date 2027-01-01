# Spec: observabilidad de detecciones de fuego en LATAM

Estado: aprobado. Vocabulario en `GLOSSARY.md`; decisiones en `docs/adr`.

## Problem Statement

Quiero saber cómo evoluciona la actividad de fuego en LATAM y si un año va mejor o peor que otro, pero los datos de la NASA son píxeles sueltos, mezclan volcanes e industria, cambian de calidad con los meses y no dicen en qué país o división están. Comparar 2025 con 2026 a mano es lento y fácil de hacer mal, y no muestra si las condiciones climáticas fueron distintas.

## Solution

Un pipeline diario en Databricks Free Edition que descarga detecciones de NASA FIRMS y clima de Open-Meteo, los refina en bronze, silver y gold, y alimenta un dashboard con mapa, avance contra el año base, ranking y contexto climático. Cubre 2025 y 2026 completos y sigue con 2027, comparando siempre a la misma fecha.

## User Stories

1. Como analista, quiero ver las detecciones acumuladas de cada año a la misma fecha, para saber cómo avanza respecto del año base.
2. Como analista, quiero la diferencia absoluta y porcentual contra el año base, para dimensionar el cambio.
3. Como analista, quiero que se omita el porcentaje cuando la base es muy pequeña, para no sacar conclusiones engañosas.
4. Como analista, quiero cambiar el año base por configuración, para comparar contra otros años.
5. Como analista, quiero que el 29 de febrero se compare con el 28 si el año base no es bisiesto, para no perder ese día.
6. Como analista, quiero un total de LATAM además de cada país, para tener la visión regional.
7. Como analista, quiero un ranking de países y divisiones, para encontrar dónde se concentra la actividad.
8. Como analista, quiero la densidad de detecciones por superficie, para comparar divisiones de distinto tamaño.
9. Como analista, quiero un mapa de detecciones, para ver su distribución.
10. Como analista, quiero la potencia radiativa (FRP), para distinguir cantidad de intensidad.
11. Como analista, quiero la proporción de detecciones nocturnas, para describir el comportamiento del fuego.
12. Como analista, quiero el clima mensual junto a las detecciones, para ver si un año fue más seco, cálido o ventoso.
13. Como analista, quiero que el clima se presente como asociación, para no confundirlo con una causa.
14. Como analista, quiero que se señalen los días provisionales, para saber qué cifras pueden cambiar.
15. Como analista, quiero que se excluyan volcanes e industria con el mismo criterio en todos los años, para que la comparación sea justa.
16. Como analista, quiero que se descarte la confianza baja en todos los años, para reducir ruido sin sesgo.
17. Como analista, quiero que las métricas digan "detecciones" y no "incendios", para no sobreinterpretarlas.
18. Como analista, quiero que se incluyan los días con cero detecciones, para que los promedios y las curvas sean correctos.
19. Como analista, quiero que solo se cuenten detecciones dentro de LATAM, para no sumar las de EE. UU. u otros vecinos.
20. Como responsable del pipeline, quiero una carga diaria automática, para no ejecutarla a mano.
21. Como responsable, quiero que cada corrida recargue los últimos días, para que una caída corta se corrija sola.
22. Como responsable, quiero que los datos científicos reemplacen a los provisionales por día completo, para no mezclar versiones.
23. Como responsable, quiero que una corrida interrumpida continúe donde quedó, para no repetir descargas.
24. Como responsable, quiero que el backfill de clima respete la cuota diaria, para no ser bloqueado.
25. Como responsable, quiero que un fallo del clima no frene las detecciones, para mantener al día lo principal.
26. Como responsable, quiero que los controles de calidad detengan gold si faltan días o hay duplicados, para no mostrar una caída falsa.
27. Como responsable, quiero un email cuando falla el job, para enterarme a tiempo.
28. Como responsable, quiero conservar los datos originales, para reconstruir las demás capas sin volver a descargar.
29. Como responsable, quiero un entorno reducido de Chile, para probar cambios gastando poca cuota.
30. Como desarrollador, quiero crear catálogo, esquemas, volumes y tablas con un DDL repetible, para reproducir el entorno.
31. Como desarrollador, quiero que la clave de FIRMS viva en un secreto y nunca aparezca en logs, para no exponerla.
32. Como desarrollador, quiero la lógica fuera de los notebooks, para poder testearla.
33. Como desarrollador, quiero que los tests corran en cada PR, para detectar regresiones antes de mergear.
34. Como desarrollador, quiero conservar el satélite en cada detección, para agregar otros más adelante.

## Implementation Decisions

- **Plataforma:** Databricks Free Edition, serverless y uso no comercial. Ambas APIs son accesibles desde el workspace.
- **Entornos:** dos catálogos con los mismos esquemas bronze, silver y gold: `latam_wildfire` (completo) y `latam_wildfire_chile` (pruebas).
- **Contrato:** el DDL define las tablas; toda escritura se ajusta a él y falla si las columnas no coinciden.
- **Fuente de fuego:** solo VIIRS NOAA-20 (ADR 0001), en peticiones de hasta 5 días para toda la región.
- **Producto vigente:** por día, SP sobre NRT y luego el lote más reciente. Un registro de ingesta guarda cada día pedido, incluso vacío.
- **Bronze** solo agrega filas y además deja el CSV en un volume. **Silver** descarta confianza baja, duplicados y lo externo a LATAM, y procesa solo los días cuyo lote cambió.
- **Fuentes estáticas:** máscara de celdas de 0,01° derivada de las detecciones SP clasificadas como volcán u otra fuente fija, aplicada por igual a SP y NRT. Silver marca y gold excluye.
- **Geografía:** 563 divisiones de 39 países y territorios (Natural Earth), simplificadas y versionadas en el repo.
- **Clima:** ERA5 diario en UTC, con unos 5 días de retraso. 674 puntos climáticos: uno por división y uno más por cada 100.000 km². Se promedian por división.
- **Cálculo:** pandas para APIs y asignación geográfica; Spark para transformaciones y Delta.
- **Avance:** acumulado desde el 1 de enero. Un acumulado es provisional desde su primer día provisional. Un año cuyos datos no empiezan el 1 de enero no se muestra.
- **Orquestación:** job diario a las 09:00 de Chile: bronze de fuego y clima en paralelo, silver, controles de calidad y gold, con reintentos y aviso por email.

## Testing Decisions

- Un buen test comprueba resultados observables (filas, valores, errores), no la implementación. Ninguno usa la red.
- **Entrada:** la frontera HTTP, con respuestas simuladas de FIRMS y Open-Meteo.
- **Salida:** los DataFrames de silver y gold, con Spark local y casos calculados a mano.
- **Integración:** ejecución real en `latam_wildfire_chile`, que cubre lo que Spark local no reproduce: notebooks, MERGE, reemplazo por día y permisos.
- **Módulos cubiertos:** ingesta, silver, geografía, clima, gold, planificación de días y DDL. Los tests existentes de cada uno sirven de referencia.

## Out of Scope

- Eventos de fuego (agrupar detecciones), índice de riesgo y predicción con ML.
- Superficie quemada y otros satélites.
- Alertas en tiempo real y uso comercial.
- Causalidad entre clima y fuego.

## Further Notes

- El último trimestre de 2026 es provisional y puede cambiar cuando la NASA publique SP.
- El backfill de clima tarda unos 4 días por la cuota gratuita; el de fuego no tiene esa espera.
- Una fuente estática nueva solo se reconoce cuando llega su SP, unos meses después.
- **Antofagasta (Chile) es ambigua:** sus detecciones se cuentan, pero el dashboard debe señalarlas con una nota. En 2025-2026, el 93 % de las no estáticas fue de día (70 % en el resto de Chile) y varias se repiten en los mismos puntos entre enero-marzo y en octubre. Parecen reflejos del sol, sin confirmar. No se filtran para no borrar fuegos reales.
- Un punto climático cada 100.000 km² es una aproximación gruesa en divisiones muy grandes.
