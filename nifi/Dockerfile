# syntax=docker/dockerfile:1-labs
FROM apache/nifi:2.12.0
ARG NIFI_VERSION

VOLUME --unset /opt/nifi/nifi-current/logs
VOLUME --unset /opt/nifi/nifi-current/conf
VOLUME --unset /opt/nifi/nifi-current/database_repository
VOLUME --unset /opt/nifi/nifi-current/flowfile_repository
VOLUME --unset /opt/nifi/nifi-current/content_repository
VOLUME --unset /opt/nifi/nifi-current/provenance_repository
VOLUME --unset /opt/nifi/nifi-current/python_extensions
VOLUME --unset /opt/nifi/nifi-current/nar_extensions
VOLUME --unset /opt/nifi/nifi-current/state
VOLUME --unset /opt/nifi/nifi-current/drivers

COPY --from=hadoop_conf core-site.xml hdfs-site.xml /etc/hadoop/conf/
COPY init.sh /opt/nifi/scripts/init.sh

USER root
RUN sed -i 's/\r$//' /opt/nifi/scripts/init.sh && chmod +x /opt/nifi/scripts/init.sh

USER nifi