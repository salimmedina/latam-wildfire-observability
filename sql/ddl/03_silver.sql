CREATE TABLE IF NOT EXISTS ${catalog}.silver.divisions (
  division_id STRING, country_code STRING, country_name STRING, division_name STRING, area_km2 DOUBLE
) COMMENT 'Primera división administrativa de cada país de LATAM';

CREATE TABLE IF NOT EXISTS ${catalog}.silver.weather_points (
  point_id STRING, division_id STRING, latitude DOUBLE, longitude DOUBLE
) COMMENT 'Puntos climáticos fijos, representativos del área de cada división';

CREATE TABLE IF NOT EXISTS ${catalog}.silver.static_sources (
  cell_lat INT, cell_lon INT, detection_count BIGINT
) COMMENT 'Celdas de 0.01 grados con fuentes estáticas, derivadas de SP';

CREATE TABLE IF NOT EXISTS ${catalog}.silver.fire_detections (
  detection_id STRING, acq_date DATE, acq_timestamp TIMESTAMP COMMENT 'UTC',
  latitude DOUBLE, longitude DOUBLE, country_code STRING, division_id STRING,
  confidence STRING COMMENT 'nominal o high', frp_mw DOUBLE,
  brightness_ti4_k DOUBLE, brightness_ti5_k DOUBLE, daynight STRING, satellite STRING,
  product STRING, is_provisional BOOLEAN COMMENT 'true si viene de NRT',
  is_static_source BOOLEAN, batch_id STRING
) COMMENT 'Detecciones limpias, sin duplicados y dentro de LATAM';

CREATE TABLE IF NOT EXISTS ${catalog}.silver.weather_daily (
  point_id STRING, division_id STRING, weather_date DATE,
  temperature_max_c DOUBLE, precipitation_mm DOUBLE, wind_speed_max_kmh DOUBLE,
  wind_gusts_max_kmh DOUBLE, et0_mm DOUBLE, relative_humidity_min_pct DOUBLE, vpd_max_kpa DOUBLE,
  source_ingested_at TIMESTAMP COMMENT 'Carga de bronze de la que proviene'
) COMMENT 'Clima diario ERA5 (día UTC) por punto climático';
