#!/usr/bin/env bash
set -Eeuo pipefail

DAEMON="${HBASE_HOME}/bin/hbase-daemon.sh"
HBASE="${HBASE_HOME}/bin/hbase"
TAIL_PID=""

umask 027

mkdir -p \
    "${HBASE_LOG_DIR}" \
    "${HBASE_PID_DIR}" \
    /var/lib/hbase/zookeeper \
    /var/lib/hbase/tmp

for file in \
    "${HADOOP_CONF_DIR}/core-site.xml" \
    "${HADOOP_CONF_DIR}/hdfs-site.xml" \
    "${HBASE_HOME}/conf/hbase-site.xml"; do
    [[ -r "$file" ]] || {
        echo "ERROR: Missing configuration: $file" >&2
        exit 1
    }
done

cleanup() {
    local exit_code=$?
    trap - EXIT INT TERM

    if [[ -n "$TAIL_PID" ]]; then
        kill "$TAIL_PID" 2>/dev/null || true
        wait "$TAIL_PID" 2>/dev/null || true
    fi

    for daemon in thrift regionserver master zookeeper; do
        "$DAEMON" stop "$daemon" >/dev/null 2>&1 || true
    done

    exit "$exit_code"
}

trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

wait_for_tcp() {
    local host="$1" port="$2"

    for ((i=0; i<60; i++)); do
        if (: > /dev/tcp/"$host"/"$port") 2>/dev/null; then
            return 0
        fi
        sleep 2
    done

    echo "ERROR: Timeout waiting for ${host}:${port}" >&2
    return 1
}

wait_for_hdfs_dir() {
    local status

    echo "Waiting for HDFS /hbase initialization..."

    for ((i=0; i<60; i++)); do
        if status="$(
            "$HBASE" org.apache.hadoop.fs.FsShell \
                -stat '%F:%u:%g:%a' /hbase 2>/dev/null
        )" && [[ "$status" =~ ^directory:hbase:hbase:(700|711)$ ]]; then
            echo "HDFS /hbase is ready."
            return 0
        fi

        sleep 5
    done

    echo "ERROR: HDFS /hbase initialization timed out." >&2
    echo "Expected: directory:hbase:hbase:(700|711)" >&2
    return 1
}

wait_for_daemon() {
    local daemon="$1"

    for ((i=0; i<60; i++)); do
        if "$DAEMON" status "$daemon" >/dev/null 2>&1; then
            return 0
        fi
        sleep 2
    done

    echo "ERROR: ${daemon} failed to start." >&2
    return 1
}

start_daemon() {
    local daemon="$1"
    shift

    echo "Starting ${daemon}..."
    "$DAEMON" start "$daemon" "$@"
    wait_for_daemon "$daemon"
}

rm -f "${HBASE_PID_DIR}"/*.pid

start_daemon zookeeper
wait_for_tcp 127.0.0.1 2181

wait_for_hdfs_dir

start_daemon master
start_daemon regionserver

echo "Waiting for HBase meta region..."

meta_ready=false
meta_output=""

for ((i=0; i<60; i++)); do
    if meta_output="$(
        printf "scan 'hbase:meta', {COLUMN=>'info:regioninfo'}\n" |
        "$HBASE" shell -n 2>&1
    )" && ! grep -Eiq 'ERROR|Exception|FATAL' <<< "$meta_output"; then
        meta_ready=true
        break
    fi

    sleep 5
done

if [[ "$meta_ready" != true ]]; then
    echo "ERROR: hbase:meta is not available." >&2
    echo "$meta_output" >&2
    exit 1
fi

echo "HBase meta region is ready."

echo "Initializing HBase tables..."
/usr/local/bin/init-tables.sh

# HappyBase uses the HBase Thrift v1 gateway.
start_daemon thrift -b 0.0.0.0 -p 9090
wait_for_tcp 127.0.0.1 9090

touch "${HBASE_LOG_DIR}/container.log"
shopt -s nullglob
log_files=("${HBASE_LOG_DIR}"/*.log "${HBASE_LOG_DIR}"/*.out)

tail -n 0 -F "${log_files[@]}" &
TAIL_PID=$!

echo "HBase is ready."
echo "Web UI: http://localhost:16010"
echo "Thrift: localhost:9090"

while sleep 10; do
    for daemon in zookeeper master regionserver thrift; do
        if ! "$DAEMON" status "$daemon" >/dev/null 2>&1; then
            echo "ERROR: ${daemon} stopped unexpectedly." >&2
            exit 1
        fi
    done
done