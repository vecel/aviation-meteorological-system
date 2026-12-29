FROM apache/hive:4.2.1

COPY --from=hadoop_conf core-site.xml hdfs-site.xml /etc/hive/conf/
COPY hive-site.xml /etc/hive/conf/
COPY init.sh /opt/hive/init.sh

USER root
RUN sed -i 's/\r$//' /opt/hive/init.sh && chmod +x /opt/hive/init.sh
RUN mkdir -p /opt/hive/metastore && chown hive /opt/hive/metastore

USER hive
ENV SERVICE_NAME=hiveserver2
ENV HIVE_CUSTOM_CONF_DIR=/etc/hive/conf

ENTRYPOINT ["/opt/hive/init.sh"]
