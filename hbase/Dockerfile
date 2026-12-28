FROM eclipse-temurin:11-jre-jammy

ARG HBASE_VERSION=2.6.7

ENV HBASE_HOME=/opt/hbase \
    HBASE_CONF_DIR=/opt/hbase/conf \
    HADOOP_CONF_DIR=/etc/hadoop/conf \
    HBASE_LOG_DIR=/var/log/hbase \
    HBASE_PID_DIR=/var/run/hbase \
    HBASE_HEAPSIZE=1024 \
    HBASE_ZK_HEAPSIZE=256

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        bash ca-certificates curl passwd procps && \
    rm -rf /var/lib/apt/lists/* && \
    groupadd --system --gid 10001 hbase && \
    useradd --system --uid 10001 --gid hbase \
        --home-dir /var/lib/hbase --create-home \
        --shell /usr/sbin/nologin hbase && \
    mkdir -p /var/log/hbase /var/run/hbase && \
    chown -R hbase:hbase /var/lib/hbase /var/log/hbase /var/run/hbase

WORKDIR /tmp

RUN set -eux; \
    ARCHIVE="hbase-${HBASE_VERSION}-hadoop3-bin.tar.gz"; \
    CHECKSUM="${ARCHIVE}.sha512"; \
    curl -fL --retry 5 --retry-delay 2 -o "$ARCHIVE" \
        "https://downloads.apache.org/hbase/${HBASE_VERSION}/${ARCHIVE}"; \
    curl -fL --retry 5 --retry-delay 2 -o "$CHECKSUM" \
        "https://downloads.apache.org/hbase/${HBASE_VERSION}/${CHECKSUM}"; \
    EXPECTED="$(sed '1s/^[^:]*:[[:space:]]*//' "$CHECKSUM" | tr -d '[:space:]' | tr '[:upper:]' '[:lower:]')"; \
    test "${#EXPECTED}" -eq 128; \
    printf '%s  %s\n' "$EXPECTED" "$ARCHIVE" | sha512sum -c -; \
    mkdir -p "$HBASE_HOME"; \
    tar -xzf "$ARCHIVE" --strip-components=1 -C "$HBASE_HOME"; \
    rm -f "$ARCHIVE" "$CHECKSUM"

RUN printf '%s\n' \
    'export HBASE_MANAGES_ZK=false' \
    'export HBASE_HEAPSIZE="${HBASE_HEAPSIZE:-1024}"' \
    'export HBASE_ZK_HEAPSIZE="${HBASE_ZK_HEAPSIZE:-256}"' \
    'export HBASE_LOG_DIR="${HBASE_LOG_DIR:-/var/log/hbase}"' \
    'export HBASE_PID_DIR="${HBASE_PID_DIR:-/var/run/hbase}"' \
    'export HBASE_CLASSPATH="${HADOOP_CONF_DIR}:${HBASE_CLASSPATH:-}"' \
    > "$HBASE_HOME/conf/hbase-env.sh"

COPY hbase-site.xml /opt/hbase/conf/hbase-site.xml
COPY start-hbase.sh init-tables.sh /usr/local/bin/

RUN chmod 755 /usr/local/bin/start-hbase.sh /usr/local/bin/init-tables.sh && \
    chown hbase:hbase /opt/hbase/conf/hbase-site.xml

USER hbase
WORKDIR /opt/hbase

ENTRYPOINT ["/usr/local/bin/start-hbase.sh"]