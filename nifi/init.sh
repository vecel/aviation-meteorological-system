#!/bin/bash

set -e

NAR_EXTENSIONS_DIR=/opt/nifi/nifi-current/nar_extensions
DRIVERS_DIR=/opt/nifi/nifi-current/drivers

NIFI_VERSION=2.12.0
HADOOP_LIBS_NAR=$NAR_EXTENSIONS_DIR/nifi-hadoop-libraries-nar-$NIFI_VERSION.nar
HADOOP_NAR=$NAR_EXTENSIONS_DIR/nifi-hadoop-nar-$NIFI_VERSION.nar
PARQUET_NAR=$NAR_EXTENSIONS_DIR/nifi-parquet-nar-$NIFI_VERSION.nar

TRINO_VERSION=351
TRINO_JAR=$DRIVERS_DIR/trino-jdbc-$TRINO_VERSION.jar

echo "Initializing NiFi environment"

if [ -f "$HADOOP_LIBS_NAR" ] && [ -f "$HADOOP_NAR" ] && [ -f "$PARQUET_NAR" ]; then
    echo "NiFi NAR extensions already exist. Skipping download."
else
    echo "Downloading NiFi NAR extensions for version $NIFI_VERSION"

    curl -fsSL -o "$HADOOP_LIBS_NAR.tmp" "https://repo1.maven.org/maven2/org/apache/nifi/nifi-hadoop-libraries-nar/$NIFI_VERSION/nifi-hadoop-libraries-nar-$NIFI_VERSION.nar"
    curl -fsSL -o "$HADOOP_NAR.tmp" "https://repo1.maven.org/maven2/org/apache/nifi/nifi-hadoop-nar/$NIFI_VERSION/nifi-hadoop-nar-$NIFI_VERSION.nar"
    curl -fsSL -o "$PARQUET_NAR.tmp" "https://repo1.maven.org/maven2/org/apache/nifi/nifi-parquet-nar/$NIFI_VERSION/nifi-parquet-nar-$NIFI_VERSION.nar"

    mv "$HADOOP_LIBS_NAR.tmp" "$HADOOP_LIBS_NAR"
    mv "$HADOOP_NAR.tmp" "$HADOOP_NAR"
    mv "$PARQUET_NAR.tmp" "$PARQUET_NAR"

    echo "NiFi NAR extensions downloaded successfully"
fi

if [ -f "$TRINO_JAR" ]; then
    echo "Trino JDBC driver version $TRINO_VERSION exists at $TRINO_JAR."
else 
    echo "Downloading Trino JDBC driver version $TRINO_VERSION to $TRINO_JAR"

    mkdir -p "$DRIVERS_DIR"
    curl -fsSL -o "$TRINO_JAR.tmp" "https://repo1.maven.org/maven2/io/trino/trino-jdbc/$TRINO_VERSION/trino-jdbc-$TRINO_VERSION.jar"
    mv "$TRINO_JAR.tmp" "$TRINO_JAR"

    echo "Trino JDBC driver downloaded successfully"
fi

HADOOP_CONF=/opt/nifi/nifi-current/conf/hadoop

if [ -f "$HADOOP_CONF/core-site.xml" ] && [ -f "$HADOOP_CONF/hdfs-site.xml" ]; then
    echo "Hadoop configuration files already exist. Skipping copy."
else
    echo "Copying Hadoop configuration files to $HADOOP_CONF"

    mkdir -p "$HADOOP_CONF"
    cp /etc/hadoop/conf/core-site.xml "$HADOOP_CONF/core-site.xml"
    cp /etc/hadoop/conf/hdfs-site.xml "$HADOOP_CONF/hdfs-site.xml"

    echo "Hadoop configuration files copied successfully"
fi

exec /opt/nifi/scripts/start.sh "$@"