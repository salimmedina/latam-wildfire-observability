"""Limpieza de detecciones y detección de fuentes estáticas."""
from pyspark.sql import Column, DataFrame, functions as F

SP_PRODUCT = "VIIRS_NOAA20_SP"


def _cell(column: str) -> Column:
    """Calcula la celda de 0.01 grados con floor, sin ruido binario."""
    return F.floor(F.col(column).cast("decimal(38,12)") * F.lit(100)).cast("int")


def drop_invalid(df: DataFrame) -> DataFrame:
    """Elimina baja confianza, coordenadas inválidas y fechas nulas."""
    valid = (
        F.col("confidence").isin("nominal", "high")
        & F.col("latitude").isNotNull()
        & F.col("longitude").isNotNull()
        & ~F.isnan(F.col("latitude"))
        & ~F.isnan(F.col("longitude"))
        & F.col("latitude").between(-90, 90)
        & F.col("longitude").between(-180, 180)
        & F.col("acq_date").isNotNull()
        & F.col("acq_timestamp").isNotNull()
    )
    return df.filter(valid)


def static_sources(bronze: DataFrame) -> DataFrame:
    """Cuenta detecciones SP de tipo 1 o 2 por celda de 0.01 grados."""
    return (
        bronze.filter(
            (F.col("product") == SP_PRODUCT)
            & F.col("type").cast("string").isin("1", "2")
        )
        .withColumn("cell_lat", _cell("latitude"))
        .withColumn("cell_lon", _cell("longitude"))
        .filter(F.col("cell_lat").isNotNull() & F.col("cell_lon").isNotNull())
        .groupBy("cell_lat", "cell_lon")
        .agg(F.count(F.lit(1)).cast("long").alias("detection_count"))
        .select("cell_lat", "cell_lon", "detection_count")
    )


def flag_static_sources(df: DataFrame, static: DataFrame) -> DataFrame:
    """Marca con un booleano no nulo si la celda es fuente estática."""
    cells = static.select(
        F.col("cell_lat").alias("_cell_lat"),
        F.col("cell_lon").alias("_cell_lon"),
        F.lit(True).alias("_is_static"),
    ).dropDuplicates(["_cell_lat", "_cell_lon"])
    tagged = df.withColumn("_cell_lat", _cell("latitude")).withColumn(
        "_cell_lon", _cell("longitude")
    )
    joined = tagged.join(cells, on=["_cell_lat", "_cell_lon"], how="left")
    return joined.withColumn(
        "is_static_source", F.coalesce(F.col("_is_static"), F.lit(False))
    ).drop("_cell_lat", "_cell_lon", "_is_static")
