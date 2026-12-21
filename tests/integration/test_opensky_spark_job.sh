#!/bin/bash

set -euo pipefail

TEST_CONFIG="$(cd -- $(dirname -- ${BASH_SOURCE[0]}) && pwd)/config.sh"
source $TEST_CONFIG

# Initialization
echo "INFO: Starting Namenode, Datanode and Spark services"
docker compose -f "$COMPOSE" up -d namenode datanode_1 spark &> /dev/null

wait_for_hdfs

# Setup
HDFS_TEST_DIR=/raw/opensky/states/date=12.12.2026
OPENSKY_FIXTURE="$FIXTURES/opensky_states.csv"
OPENSKY_JOB="$SPARK_JOBS/test_clean_opensky.py"

echo "INFO: Putting opensky_states.csv fixture to HDFS"
docker exec -i namenode hdfs dfs -put -f - "$HDFS_TEST_DIR/opensky_states.csv" < "$OPENSKY_FIXTURE"

echo "INFO: Executing clean_opensky.py job"
docker exec spark /opt/spark/bin/spark-submit \
    --py-files /opt/env/nearest.py \
    /opt/spark/jobs/clean_opensky.py 2> /dev/null &> /dev/null

echo "INFO: Verifying cleaned OpenSky output"
docker cp $OPENSKY_JOB spark:/tmp/test_clean_opensky.py &> /dev/null
docker exec spark /opt/spark/bin/spark-submit \
    /tmp/test_clean_opensky.py \
    hdfs://namenode:8020/clean/opensky/states/date=12.12.2026.parquet 2> /dev/null

exit 0