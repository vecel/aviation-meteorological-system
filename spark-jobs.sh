#!/bin/bash

set -euo pipefail

case "${1:-}" in
    clean_opensky)
        JOB_NAME="clean_opensky.py"
        ;;
    clean_openaq)
        JOB_NAME="clean_openaq.py"
        ;;
    *)
        echo "Usage: $0 {clean_opensky|clean_openaq}" >&2
        exit 1
        ;;
esac

docker exec spark /opt/spark/bin/spark-submit \
    --py-files /opt/env/nearest.py,/opt/env/_grid_matcher.py,/opt/env/_load_grid_axes.py \
    /opt/spark/jobs/$JOB_NAME