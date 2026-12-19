from functools import reduce

from pyspark.sql import SparkSession
from pyspark.sql import functions as f

from nearest import nearest_grid_points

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

@f.udf()
def _nearest_grid_point(lat, lon):
    return nearest_grid_points(lat, lon)


def process_directory(directory):
    df = (
        spark.read.csv(directory, schema=schema, header=True)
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

    null_rows = reduce(lambda a, b: a | b, (f.col(c).isNull() for c in df.columns))

    errors = df.filter(null_rows)
    clean = df.filter(~null_rows)
    output_name = Path(directory).getName() + ".parquet"

    # Might be useful to gather few test cases
    # clean.select(["latitude", "longitude", "grid_point"]).show(10)

    clean.write.parquet(f"/clean/opensky/states/{output_name}", mode="overwrite")
    errors.write.parquet(f"/errors/opensky/states/{output_name}", mode="overwrite")

for status in fs.listStatus(raw_path):
    if status.isDirectory():
        dir_name = status.getPath().toString()
        print(f"Processing raw data from directory: {dir_name}")
        process_directory(dir_name)
