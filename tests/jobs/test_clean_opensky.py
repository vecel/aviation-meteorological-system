import math
import sys

from pyspark.sql import SparkSession

spark = SparkSession.builder.appName("assert-opensky-output").getOrCreate()

hdfs_path = sys.argv[1]

rows = spark.read.parquet(hdfs_path).collect()
assert len(rows) == 1, f"Expected one clean row, found {len(rows)}"

actual = rows[0].asDict()

assert actual["timestamp"] == 1797865946, f"Expected timestamp 1797865946, found {actual['timestamp']}"
assert actual["icao24"] == "39de4f", f"Expected icao24 39de4f, found {actual['icao24']}"
