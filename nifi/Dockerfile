FROM apache/nifi:2.12.0
ARG NIFI_VERSION

COPY --from=hadoop_conf core-site.xml hdfs-site.xml /etc/hadoop/conf/
COPY init.sh /opt/nifi/scripts/init.sh

USER root
RUN sed -i 's/\r$//' /opt/nifi/scripts/init.sh && chmod +x /opt/nifi/scripts/init.sh
USER nifi