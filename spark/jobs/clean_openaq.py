from datetime import datetime, timezone
from functools import reduce
from operator import or_

from pyspark import StorageLevel
from pyspark.sql import SparkSession, DataFrame
from pyspark.sql import functions as F
from pyspark.sql.types import (
    DoubleType,
    FloatType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)


SCHEMA = StructType([
    StructField("LocationID", IntegerType(), nullable=False),
    StructField("Longitude", DoubleType(), nullable=False),
    StructField("Latitude", DoubleType(), nullable=False),
    StructField("SensorID", LongType(), nullable=False),
    StructField("DatetimeFromUTC", TimestampType(), nullable=False),
    StructField("DatetimeToUTC", TimestampType(), nullable=False),
    StructField("Interval", StringType(), nullable=False),
    StructField("Value", DoubleType(), nullable=False),
    StructField("ParameterName", StringType(), nullable=False),
    StructField("Unit", StringType(), nullable=False),
])

TIMESTAMP_FORMAT = "yyyy-MM-dd HH:mm:ssXXX"

ERROR_PATH = "/errors/openaq"
CLEAN_PATH = "/clean/openaq"


def process_directory(spark: SparkSession, directory: str) -> None:
    """
    Load, validate, deduplicate, and persist OpenAQ sensor measurements.

    CSV files are initially read as strings to support explicit type
    conversion and the detection of repeated header rows.

    Records containing null, empty, or invalid values are written to
    the error dataset. Valid records are deduplicated and written
    separately in Parquet format.

    Args:
        spark: Active SparkSession.
        directory: Directory containing source CSV files.
    """

    # Read all columns as strings to enable controlled type conversion.
    raw_schema = StructType([
        StructField(field.name, StringType(), nullable=True)
        for field in SCHEMA.fields
    ])

    # Columns: LocationID   Longitude   Latitude    SensorID    DatetimeFromUTC             DatetimeToUTC               Interval    Value   ParameterName   Unit
    # Sample:  2513         -1.829999   52.437165   4892        2016-04-14 19:00:00+00:00   2016-04-14 20:00:00+00:00   01:00:00    23.0    pm25            µg/m³
    raw_df = (
        spark.read
        .option("header", True)
        .schema(raw_schema)
        .csv(f"{directory.rstrip('/')}/*.csv")
        .filter(
            (F.trim(F.col("LocationID")) != "LocationID") |
            F.col("LocationID").isNull()
        )
    )

    # Apply the target schema, using an explicit format for timestamps.
    converted_df = raw_df.select([
        (
            F.to_timestamp(F.col(field.name), TIMESTAMP_FORMAT)
            if isinstance(field.dataType, TimestampType)
            else F.col(field.name).cast(field.dataType)
        ).alias(field.name)
        for field in SCHEMA.fields
    ]).persist(StorageLevel.MEMORY_AND_DISK)

    # Identify records with null, empty, or incorrectly converted values.
    float_fields = {
        f.name for f in SCHEMA.fields if isinstance(f.dataType, (DoubleType, FloatType))
    }

    conditions = []

    for field in SCHEMA.fields:
        col = F.col(field.name)
        cond = col.isNull()

        if isinstance(field.dataType, StringType):
            cond = cond | (F.trim(col) == "")

        elif isinstance(field.dataType, (DoubleType, FloatType)):
            cond = cond | F.isnan(col)

        conditions.append(cond)

    has_invalid_values = reduce(or_, conditions)

    has_invalid_values = reduce(or_, conditions)
    errors = converted_df.filter(has_invalid_values)

    # Retain valid records and remove duplicates based on the measurement key.
    clean = (
        converted_df
        .filter(~has_invalid_values)
        .dropDuplicates([
            "LocationID",
            "SensorID",
            "DatetimeFromUTC",
            "Unit",
        ])
        .withColumns({
            "Year" : F.year("DatetimeFromUTC"),
            "Month" : F.month("DatetimeFromUTC")
        })
    )

    # Persist both datasets in Parquet format.
    # Writing the error dataset even when empty prevents stale results.
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")

    errors.coalesce(1).write.mode("overwrite").partitionBy("Year", "Month").parquet(f"{ERROR_PATH}/{timestamp}")
    clean.coalesce(1).write.mode("overwrite").parquet(CLEAN_PATH)


if __name__ == "__main__":
    spark = (
        SparkSession.builder
        .appName("OpenAQDataProcessing")
        .getOrCreate()
    )

    # Ensure consistent timestamp representation across the application.
    spark.conf.set("spark.sql.session.timeZone", "UTC")

    process_directory(spark, "/raw/openaq")
