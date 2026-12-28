#!/usr/bin/env bash

set -Eeuo pipefail

export HBASE_HOME="${HBASE_HOME:-/opt/hbase}"

echo "========================================"
echo "Initializing HBase tables"
echo "========================================"

"${HBASE_HOME}/bin/hbase" shell -n <<'HBASE'

create 'smoke', 'cf' unless exists('smoke')

HBASE

echo "HBase tables initialized successfully."