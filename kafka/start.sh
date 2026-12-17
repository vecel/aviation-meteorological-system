#!/usr/bin/env bash
set -Eeuo pipefail

READY_FILE="/tmp/kafka-topics-initialized"
KAFKA_RUN="/etc/kafka/docker/run"
KAFKA_API_CHECK="/opt/kafka/bin/kafka-broker-api-versions.sh"

rm -f "$READY_FILE"

[[ -x "$KAFKA_RUN" ]] || {
  echo "ERROR: official Kafka startup script not found or not executable: $KAFKA_RUN" >&2
  exit 1
}

# Keep the official Apache image startup flow (configuration + KRaft storage formatting).
"$KAFKA_RUN" &
KAFKA_PID=$!

cleanup() {
  local status=$?
  trap - EXIT INT TERM
  if kill -0 "$KAFKA_PID" 2>/dev/null; then
    kill -TERM "$KAFKA_PID" 2>/dev/null || true
    wait "$KAFKA_PID" || true
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

ready=false
for ((attempt = 1; attempt <= 60; attempt++)); do
  if "$KAFKA_API_CHECK" --bootstrap-server localhost:9092 >/dev/null 2>&1; then
    ready=true
    break
  fi

  if ! kill -0 "$KAFKA_PID" 2>/dev/null; then
    status=1
    wait "$KAFKA_PID" || status=$?
    echo "ERROR: Kafka process exited before becoming ready (status=$status)." >&2
    exit "$status"
  fi

  sleep 2
done

[[ "$ready" == true ]] || {
  echo "ERROR: Kafka did not become ready at localhost:9092 within 120 seconds." >&2
  exit 1
}

# Create/update topics before marking the service healthy.
BOOTSTRAP_SERVER="localhost:9092" \
TOPICS_FILE="/opt/kafka/topics.conf" \
  /bin/bash /opt/kafka/init.sh

touch "$READY_FILE"
echo "Kafka is ready; topics from topics.conf have been initialized."

# Keep this wrapper alive for the lifetime of the broker process.
wait "$KAFKA_PID"
