#!/bin/bash

set -e

export HADOOP_CONF_DIR=/etc/hive/conf

# Folders are created by hadoop/init-hdfs.sh. /warehouse is prepared last, so it means "ready".
until hdfs dfs -test -w /warehouse && hdfs dfsadmin -safemode get | grep -q "OFF"; do
    echo "Waiting for HDFS and /warehouse"
    sleep 3
done

echo "HDFS is ready. Starting HiveServer2"

# Original image entrypoint: creates the metastore schema if needed and starts Hive.
exec /entrypoint.sh
