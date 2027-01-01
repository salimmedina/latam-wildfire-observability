CREATE TABLE IF NOT EXISTS ${catalog}.gold.daily_summary (
  summary_date DATE, country_code STRING, country_name STRING, division_id STRING, division_name STRING,
  detections BIGINT, frp_total_mw DOUBLE, is_provisional BOOLEAN
) COMMENT 'Detecciones diarias por división, sin fuentes estáticas. Incluye días con cero';

CREATE TABLE IF NOT EXISTS ${catalog}.gold.yearly_progress (
  country_code STRING COMMENT 'LATAM para el total', country_name STRING, year INT, month_day STRING COMMENT 'MM-dd',
  summary_date DATE, cumulative_detections BIGINT, cumulative_frp_mw DOUBLE,
  base_cumulative_detections BIGINT, difference BIGINT,
  difference_pct DOUBLE COMMENT 'NULL si la base es muy pequeña', is_provisional BOOLEAN
) COMMENT 'Avance: acumulado desde el 1 de enero contra el año base a la misma fecha';

CREATE TABLE IF NOT EXISTS ${catalog}.gold.fire_intensity (
  country_code STRING, country_name STRING, year INT, month INT,
  detections BIGINT, frp_mean_mw DOUBLE, frp_median_mw DOUBLE, frp_p95_mw DOUBLE, frp_max_mw DOUBLE, night_share DOUBLE
) COMMENT 'Distribución mensual de la potencia radiativa';

CREATE TABLE IF NOT EXISTS ${catalog}.gold.geographic_summary (
  year INT, country_code STRING, country_name STRING, division_id STRING, division_name STRING,
  detections BIGINT, frp_total_mw DOUBLE, detections_per_1000_km2 DOUBLE, rank_in_year INT
) COMMENT 'Ranking anual de divisiones';

CREATE TABLE IF NOT EXISTS ${catalog}.gold.weather_context (
  country_code STRING, country_name STRING, division_id STRING, division_name STRING, year INT, month INT,
  detections BIGINT, weather_days BIGINT, temperature_max_mean_c DOUBLE, precipitation_total_mm DOUBLE,
  wind_speed_max_mean_kmh DOUBLE, relative_humidity_min_mean_pct DOUBLE, vpd_max_mean_kpa DOUBLE, et0_total_mm DOUBLE
) COMMENT 'Clima mensual junto a detecciones. Muestra asociación, no causa';
