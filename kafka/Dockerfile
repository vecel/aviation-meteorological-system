# syntax=docker/dockerfile:1-labs
FROM apache/kafka:4.4.0

VOLUME --unset /etc/kafka/secrets
VOLUME --unset /mnt/shared/config
VOLUME --unset /var/lib/kafka/data

# Run the official image scripts as appuser, but make the added scripts executable.
USER root
COPY start.sh init.sh topics.conf /opt/kafka/
RUN sed -i 's/\r$//' /opt/kafka/start.sh /opt/kafka/init.sh \
    && chmod 755 /opt/kafka/start.sh /opt/kafka/init.sh \
    && chmod 644 /opt/kafka/topics.conf
USER appuser
