# 01: Limpiar el repo y dejar un solo entorno

**What to build:** El repo queda solo con lo que usa el diseño v2 y con una sola configuración: catálogo `latam_wildfire`, solo Chile. Se conserva lo reutilizable: cliente HTTP, FIRMS, Open-Meteo, días pendientes, divisiones y puntos climáticos, configuración común, ejecutor de notebooks y CI.

**Blocked by:** Ninguno (puede empezar ya)

**Status:** ready-for-agent

**Rama:** `feature/wildfire-pipeline` (ya existe)

Spec: `docs/specs/wildfire-pipeline.md`. Flujo de trabajo: `docs/agents/issue-tracker.md`.

- [ ] Eliminados el notebook de exploración, los documentos vacíos, los módulos de bronze, silver, gold y calidad del diseño viejo, sus notebooks, los DDL con columnas escritas a mano y sus tests
- [ ] Eliminada la asignación de divisiones en Python; se conserva la generación de divisiones y puntos climáticos
- [ ] Una sola configuración; el ejecutor de notebooks ya no pide elegir entre `dev` y `prod`
- [ ] La definición vieja del job y su script de despliegue no quedan apuntando a notebooks inexistentes (se rehacen en el ticket 10)
- [ ] En `latam_wildfire`, se comprueba que las tablas del diseño viejo están vacías y se eliminan; si alguna tiene filas, se detiene y se pregunta
- [ ] Esquemas `bronze`, `silver` y `gold` y el volume de landing siguen existiendo, y su creación se puede repetir sin error
- [ ] `latam_wildfire_chile` no se toca: se necesita para comparar en el ticket 09
- [ ] La introducción del glosario habla de Chile y no de Latinoamérica
- [ ] Los tests restantes pasan
