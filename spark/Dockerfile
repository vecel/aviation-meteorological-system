FROM apache/spark:3.5.10-python3

COPY --from=hadoop_conf core-site.xml hdfs-site.xml /etc/hadoop/conf/
ENV HADOOP_CONF_DIR=/etc/hadoop/conf
ENV YARN_CONF_DIR=/etc/hadoop/conf 

USER root
RUN apt-get update && apt-get install -y python3-venv zip

WORKDIR /opt/env
COPY --from=common requirements.txt .

RUN python3 -m venv .venv 
RUN .venv/bin/pip install --no-cache-dir -r requirements.txt

COPY --from=common geo_grid/ geo_grid/

RUN chown -R spark /opt/env

WORKDIR /opt/spark/work-dir
USER spark