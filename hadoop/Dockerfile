# syntax=docker/dockerfile:1
FROM python:3.11-slim AS grid_build
WORKDIR /seed

COPY --from=geo_grid /generate_grid.py /grid_config.json ./

RUN python - <<'PYTHON'
import json
from pathlib import Path
from generate_grid import generate_grid

generate_grid(output_path="grid_points.csv")
config = json.loads(Path("grid_config.json").read_text())
Path("hdfs-path").write_text(config["hdfs_path"])
PYTHON

FROM apache/hadoop:3.5.0
USER root

RUN mkdir -p /hadoop/dfs && chown -R hadoop:hadoop /hadoop/dfs

COPY --from=hadoop_conf core-site.xml hdfs-site.xml ./etc/hadoop
COPY init-hdfs.sh /opt/hadoop/init-hdfs.sh

COPY --from=grid_build --chown=hadoop:hadoop /seed/grid_points.csv /seed/hdfs-path /opt/hadoop/reference/

RUN sed -i 's/\r$//' /opt/hadoop/init-hdfs.sh && chmod +x /opt/hadoop/init-hdfs.sh

USER hadoop