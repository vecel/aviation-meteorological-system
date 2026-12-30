#!/bin/bash

# Set common configuration used across integration tests

PROJECT_DIR=$(cd -- $(dirname -- ${BASH_SOURCE[0]}) && cd ../.. && pwd)

readonly COMPOSE="$PROJECT_DIR/compose.test.yaml"
readonly FIXTURES="$PROJECT_DIR/tests/fixtures"
readonly SPARK_JOBS="$PROJECT_DIR/tests/jobs"

cleanup() {
    test_status=$?
    echo "INFO: Shutting down compose services."
    docker compose -f "$COMPOSE" down &> /dev/null

    if [[ $test_status == 0 ]]; then
        echo "TEST PASSED"
    else
        echo "TEST FAILED"
    fi
    exit "$test_status"
}

wait_for_hdfs() {
    local timeout=30
    local interval=1
    local elapsed=0

    while [[ elapsed -le timeout ]]; do
        if safe_mode=$(docker exec namenode hdfs dfsadmin -safemode get 2>/dev/null) &&
            [[ "$safe_mode" == *"Safe mode is OFF"* ]] &&
            docker exec namenode hdfs dfs -test -d /raw &&
            docker exec namenode hdfs dfs -test -d /clean &&
            docker exec namenode hdfs dfs -test -d /errors &&
            docker exec namenode hdfs dfs -test -d /reference; then
            echo "INFO: HDFS is ready for writes"
            return 0
        fi

        sleep "$interval"
        ((elapsed += interval))
    done

    echo "ERROR: HDFS did not become writable within ${timeout}s" >&2
    return 1
}

trap cleanup EXIT
