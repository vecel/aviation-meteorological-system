from functools import reduce

from pyspark.sql import SparkSession
from pyspark.sql import functions as f

spark = SparkSession.builder.getOrCreate()
context = spark.sparkContext

jvm = context._jvm
hadoop_conf = spark._jsc.hadoopConfiguration()
fs = jvm.org.apache.hadoop.fs.FileSystem.get(hadoop_conf)
Path = jvm.org.apache.hadoop.fs.Path

raw_path = Path("/raw/opensky/states")

schema = """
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


def process_directory(directory):
    df = (
        spark.read.csv(directory, schema=schema, header=True)
        .dropDuplicates(subset=["timestamp", "icao24"])
        .dropna(subset=["timestamp", "icao24"])
        .drop("sensors")
        .fillna("Unknown", subset=["origin_country", "callsign", "squawk"])
        .fillna(0, subset="category")
        .filter("time_position <= last_contact")
        .withColumns({
            "velocity":
                f.when(
                    f.col("on_ground"), f.coalesce(f.col("velocity"), f.lit(0.0))
                ).otherwise(f.col("velocity")),
            "vertical_rate":
                f.when(
                    f.col("on_ground"), f.coalesce(f.col("vertical_rate"), f.lit(0.0))
                ).otherwise(f.col("vertical_rate")),
            "geo_altitude":
                f.when(
                    f.col("on_ground"), f.coalesce(f.col("geo_altitude"), f.lit(0.0))
                ).otherwise(f.col("geo_altitude")),
            "is_baro_altitude_missing":
                f.when(
                    f.col("baro_altitude").isNull(), f.lit(True)
                ).otherwise(f.lit(False)),
            "is_geo_altitude_missing":
                f.when(
                    f.col("geo_altitude").isNull(), f.lit(True)
                ).otherwise(f.lit(False)),
            "is_vertical_rate_missing":
                f.when(
                    f.col("vertical_rate").isNull(), f.lit(True)
                ).otherwise(f.lit(False))
        })
        .fillna(0.0, subset=["baro_altitude", "geo_altitude", "vertical_rate"])
    )

    null_rows = reduce(lambda a, b: a | b, (f.col(c).isNull() for c in df.columns))

    errors = df.filter(null_rows)
    clean = df.filter(~null_rows)
    output_name = Path(directory).getName() + ".parquet"

    clean.write.parquet(f"/clean/opensky/states/{output_name}")
    errors.write.parquet(f"/errors/opensky/states/{output_name}")


for status in fs.listStatus(raw_path):
    if status.isDirectory():
        dir_name = status.getPath().toString()
        print(f"Processing raw data from directory: {dir_name}")
        process_directory(dir_name)