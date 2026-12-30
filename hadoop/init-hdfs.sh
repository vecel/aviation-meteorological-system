#!/bin/bash

set -e
ID=""

if [ "$1" = "namenode" ]; then
    echo "Configuring node as a NameNode"
    hdfs namenode &
    ID=$!
elif [ "$1" = "datanode" ]; then
    echo "Configuring node as a DataNode"
    hdfs datanode
    exit 0
else
    echo "Provide node role: 'namenode' or 'datanode'"
    exit 1
fi

until hdfs dfs -test -d / && ! hdfs dfsadmin -safemode get | grep -q "ON"; do
    echo "HDFS initialization. Waiting for NameNode to exit safe mode"
    sleep 3
done

echo "Initializing warehouse directories"

hdfs dfs -mkdir -p /raw
hdfs dfs -chgrp -R raw /raw
hdfs dfs -chmod -R 775 /raw

hdfs dfs -mkdir -p /clean
hdfs dfs -chgrp -R clean /clean
hdfs dfs -chmod -R 775 /clean

hdfs dfs -mkdir -p /errors
hdfs dfs -chgrp -R clean /errors
hdfs dfs -chmod -R 775 /errors

hdfs dfs -mkdir -p /hbase
hdfs dfs -chown -R hbase:hbase /hbase
hdfs dfs -chmod -R 700 /hbase

# Hive: temporary files and its own tables.
hdfs dfs -mkdir -p /tmp
hdfs dfs -chmod 1777 /tmp

hdfs dfs -mkdir -p /warehouse
hdfs dfs -chown hive:hive /warehouse

# Publish the reference grid once per HDFS instance and grid version.
seed=/opt/hadoop/reference
grid_path=$(cat "$seed/hdfs-path")
hdfs dfs -mkdir -p "$(dirname "$grid_path")"

if ! hdfs dfs -test -e "$grid_path"; then
    # A new NameNode can leave safe mode before its first DataNode registers.
    until hdfs dfsadmin -report -live | grep -Eq '^Live datanodes \([1-9][0-9]*\)'; do
        sleep 3
    done
    hdfs dfs -put "$seed/grid_points.csv" "$grid_path"
fi

wait "$ID"