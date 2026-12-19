FROM apache/kafka:4.4.0

# Run the official image scripts as appuser, but make the added scripts executable.
USER root
COPY start.sh init.sh topics.conf /opt/kafka/
RUN chmod 755 /opt/kafka/start.sh /opt/kafka/init.sh \
    && chmod 644 /opt/kafka/topics.conf
USER appuser
