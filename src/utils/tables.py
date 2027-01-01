"""Escritura en tablas existentes, respetando el esquema definido en sql/ddl."""
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F


def conform(spark: SparkSession, df: DataFrame, table: str) -> DataFrame:
    """Ordena y convierte las columnas al esquema de la tabla; falla si sobra o falta alguna."""
    schema = spark.table(table).schema
    if set(df.columns) != set(schema.names):
        raise ValueError(f"{table}: columnas distintas {sorted(set(df.columns) ^ set(schema.names))}")
    return df.select([F.col(f.name).cast(f.dataType).alias(f.name) for f in schema])


def overwrite(spark: SparkSession, df: DataFrame, table: str) -> None:
    """Reemplaza todo el contenido de la tabla."""
    conform(spark, df, table).write.mode("overwrite").insertInto(table)
