CREATE CATALOG IF NOT EXISTS ${catalog} COMMENT 'Observabilidad de detecciones de fuego y contexto climático en LATAM';
CREATE SCHEMA IF NOT EXISTS ${catalog}.bronze COMMENT 'Datos tal como los entregan NASA FIRMS y Open-Meteo';
CREATE SCHEMA IF NOT EXISTS ${catalog}.silver COMMENT 'Detecciones limpias y clima diario, ubicados por división';
CREATE SCHEMA IF NOT EXISTS ${catalog}.gold COMMENT 'Métricas listas para el dashboard';
CREATE VOLUME IF NOT EXISTS ${catalog}.bronze.landing COMMENT 'Archivos crudos descargados de las APIs';
