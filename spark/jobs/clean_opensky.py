from functools import reduce
from pyspark import StorageLevel
from pyspark.sql import SparkSession
from pyspark.sql import functions as f
from pyspark.sql.types import LongType
from typing import Iterator, Tuple

import numpy as np
import pandas as pd

from nearest import GridMatcher, load_grid_axes, GRID_URL

spark = SparkSession.builder.getOrCreate()
context = spark.sparkContext

jvm = context._jvm
hadoop_conf = spark._jsc.hadoopConfiguration()
fs = jvm.org.apache.hadoop.fs.FileSystem.get(hadoop_conf)
Path = jvm.org.apache.hadoop.fs.Path


GRID_K = 1
SCHEMA = """
    timestamp INT NOT NULL,
    icao24 STRING NOT NULL,
    callsign STRING,
    origin_country STRING,
    time_position INT,
    last_contact INT,
    longitude FLOAT,
    latitude FLOAT,
    baro_altitude FLOAT,
    on_ground BOOLEAN,
    velocity FLOAT,
    true_track FLOAT,
    vertical_rate FLOAT,
    sensors STRING,
    geo_altitude FLOAT,
    squawk STRING,
    spi BOOLEAN,
    position_source INT,
    category INT
"""
RAW_PATH = Path("/raw/opensky/states")

# ============================================================
# DRIVER: execute once per Spark application
# ============================================================

lat_axis, lon_axis = load_grid_axes(GRID_URL)
matcher = GridMatcher(lat_axis, lon_axis)
matcher.prepare(k=GRID_K)
grid_matcher_bc = spark.sparkContext.broadcast(matcher)


@f.pandas_udf(LongType())
def _nearest_grid_point(
    batches: Iterator[Tuple[pd.Series, pd.Series]],
) -> Iterator[pd.Series]:

    # Obtain the already prepared matcher.
    # No HDFS requests and no KD-Tree construction here.
    local_matcher = grid_matcher_bc.value

    # Initialize once per UDF iterator invocation,
    # then process all Arrow batches.
    for lat, lon in batches:

        lat_values = pd.to_numeric(
            lat, errors="coerce"
        ).to_numpy(dtype=np.float64, na_value=np.nan)

        lon_values = pd.to_numeric(
            lon, errors="coerce"
        ).to_numpy(dtype=np.float64, na_value=np.nan)

        ids = local_matcher.k_nearest(
            lat_values,
            lon_values,
            k=GRID_K,
        )

        yield pd.Series(
            np.asarray(ids, dtype=np.int64).reshape(-1),
            index=lat.index,
        )


def process_directory(directory):
    df = (
        spark.read.csv(directory, schema=SCHEMA, header=True)
        .dropna(subset=["timestamp", "icao24"])
        .dropDuplicates(subset=["timestamp", "icao24"])
        .drop("sensors")
        .fillna("Unknown", subset=["origin_country", "callsign", "squawk"])
        .fillna(0, subset="category")
        .filter((f.col("time_position").isNotNull()) &
                (f.col("last_contact").isNotNull()) &
                (f.col("time_position") <= f.col("last_contact"))
        )
        .withColumns({
            name: f.when(
                    f.col("on_ground"), f.coalesce(f.col(name), f.lit(0.0))
                ).otherwise(f.col(name))
            for name in ["velocity", "vertical_rate", "geo_altitude"]
        })
        .withColumns({
            f"is_{name}_missing": f.col(name).isNull()
            for name in ["baro_altitude", "geo_altitude", "vertical_rate"]
        })
        .withColumn("grid_point", _nearest_grid_point(f.col("latitude"), f.col("longitude")))
        .fillna(0.0, subset=["baro_altitude", "geo_altitude", "vertical_rate"])
    )

    df.persist(StorageLevel.MEMORY_AND_DISK)

    output_name = Path(directory).getName() + ".parquet"

    # Might be useful to gather few test cases
    # clean.select(["latitude", "longitude", "grid_point"]).show(10)
    try:
        null_rows = reduce(lambda a, b: a | b, (f.col(c).isNull() for c in df.columns))
        errors = df.filter(null_rows)
        clean = df.filter(~null_rows)
        
        clean.write.parquet(f"/clean/opensky/states/{output_name}", mode="overwrite")
        errors.write.parquet(f"/errors/opensky/states/{output_name}", mode="overwrite")
    finally:
        df.unpersist(blocking=True)


if __name__ == "__main__":
    try:
        for status in fs.listStatus(RAW_PATH):
            if status.isDirectory():
                dir_name = status.getPath().toString()
                print(f"Processing raw data from directory: {dir_name}")
                process_directory(dir_name)

    finally:
        grid_matcher_bc.destroy(blocking=True)