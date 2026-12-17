#!/bin/bash

set -euo pipefail

if [[ "${1:-}" == "clean_opensky" ]]; then
    JOB_NAME="clean_opensky.py"
else
    echo "Usage: $0 clean_opensky" >&2
    exit 1
fi

docker exec spark /opt/spark/bin/spark-submit \
    --py-files /opt/env/geo_grid/generate_grid.py,/opt/env/geo_grid/nearest.py \
    /opt/spark/jobs/$JOB_NAME