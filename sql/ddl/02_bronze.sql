CREATE TABLE IF NOT EXISTS ${catalog}.bronze.firms_detections (
  latitude STRING, longitude STRING, bright_ti4 STRING, scan STRING, track STRING,
  acq_date STRING, acq_time STRING, satellite STRING, instrument STRING, confidence STRING,
  version STRING, bright_ti5 STRING, frp STRING, daynight STRING,
  type STRING COMMENT 'Solo viene en SP; NULL en NRT',
  product STRING COMMENT 'VIIRS_NOAA20_SP o VIIRS_NOAA20_NRT',
  batch_id STRING, ingested_at TIMESTAMP
) COMMENT 'Detecciones FIRMS sin modificar. Solo se agregan filas';

CREATE TABLE IF NOT EXISTS ${catalog}.bronze.firms_ingestion_log (
  batch_id STRING, product STRING, acq_date DATE, row_count BIGINT, ingested_at TIMESTAMP
) COMMENT 'Una fila por día pedido, también cuando el día vino vacío';

CREATE TABLE IF NOT EXISTS ${catalog}.bronze.open_meteo_responses (
  point_id STRING, start_date DATE, end_date DATE,
  payload STRING COMMENT 'JSON original de la API para ese punto',
  batch_id STRING, ingested_at TIMESTAMP
) COMMENT 'Respuestas ERA5 de Open-Meteo sin modificar. Solo se agregan filas';
