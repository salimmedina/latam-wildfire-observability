"""Controles que deben pasar antes de actualizar gold."""
from dataclasses import dataclass
from datetime import date

from pyspark.sql import SparkSession


@dataclass(frozen=True)
class Check:
    name: str
    status: str  # OK, AVISO o FALLA
    detail: str


def run_checks(spark: SparkSession, catalog: str, start: date, end: date) -> list[Check]:
    """Evalúa días faltantes, duplicados, valores inválidos y frescura del clima."""

    def value(query: str):
        return spark.sql(query).first()[0]

    log = f"{catalog}.bronze.firms_ingestion_log"
    fire = f"{catalog}.silver.fire_detections"
    missing = value(f"""
        SELECT count(*) FROM (SELECT explode(sequence(DATE'{start}', DATE'{end}')) AS day)
        LEFT ANTI JOIN {log} ON day = acq_date""")
    duplicates = value(f"SELECT count(*) - count(DISTINCT detection_id) FROM {fire}")
    invalid = value(f"""
        SELECT count(*) FROM {fire} WHERE latitude IS NULL OR longitude IS NULL
        OR abs(latitude) > 90 OR abs(longitude) > 180 OR country_code IS NULL OR division_id IS NULL
        OR acq_date IS NULL OR is_static_source IS NULL OR confidence NOT IN ('nominal', 'high')""")
    mixed = value(f"""
        SELECT count(*) FROM (SELECT acq_date FROM {fire} GROUP BY acq_date
        HAVING count(DISTINCT batch_id) > 1 OR count(DISTINCT product) > 1)""")
    empty = value(f"""
        SELECT count(*) FROM (SELECT acq_date FROM {log} GROUP BY acq_date HAVING max(row_count) = 0)""")
    weather = value(f"SELECT max(weather_date) FROM {catalog}.silver.weather_daily")

    def must_be_zero(name: str, count: int) -> Check:
        return Check(name, "FALLA" if count else "OK", str(count))

    return [
        must_be_zero("días sin cargar", missing),
        must_be_zero("detecciones duplicadas", duplicates),
        must_be_zero("detecciones inválidas", invalid),
        must_be_zero("días con lotes mezclados", mixed),
        Check("días sin ninguna detección", "AVISO" if empty else "OK", str(empty)),
        Check("último día con clima", "OK" if weather else "AVISO", str(weather)),
    ]
