#!/usr/bin/env bash
set -Eeuo pipefail

BOOTSTRAP_SERVER="${BOOTSTRAP_SERVER:-localhost:9092}"
TOPICS_FILE="${TOPICS_FILE:-/opt/kafka/topics.conf}"
KAFKA_TOPICS="/opt/kafka/bin/kafka-topics.sh"
KAFKA_CONFIGS="/opt/kafka/bin/kafka-configs.sh"
REPLICATION_FACTOR=1

trim() {
  local value="$1"
  value="${value#"${value%%[![:space:]]*}"}"
  value="${value%"${value##*[![:space:]]}"}"
  printf '%s' "$value"
}

[[ -r "$TOPICS_FILE" ]] || {
  echo "ERROR: topics file not found or unreadable: $TOPICS_FILE" >&2
  exit 1
}

[[ -x "$KAFKA_TOPICS" && -x "$KAFKA_CONFIGS" ]] || {
  echo "ERROR: Kafka CLI tools not found or not executable under /opt/kafka/bin" >&2
  exit 1
}

# Safe to run repeatedly; this also makes manual reruns possible.
ready=false
for ((attempt = 1; attempt <= 60; attempt++)); do
  if "$KAFKA_TOPICS" --bootstrap-server "$BOOTSTRAP_SERVER" --list >/dev/null 2>&1; then
    ready=true
    break
  fi
  sleep 2
done

[[ "$ready" == true ]] || {
  echo "ERROR: Kafka did not become available at $BOOTSTRAP_SERVER" >&2
  exit 1
}

processed=0
while IFS= read -r line || [[ -n "$line" ]]; do
  line="${line%$'\r'}"
  trimmed_line="$(trim "$line")"
  [[ -z "$trimmed_line" || "$trimmed_line" == \#* ]] && continue

  IFS='|' read -r topic partitions retention_hours cleanup_policy extra <<< "$line"
  topic="$(trim "${topic:-}")"
  partitions="$(trim "${partitions:-}")"
  retention_hours="$(trim "${retention_hours:-}")"
  cleanup_policy="$(trim "${cleanup_policy:-}")"
  extra="$(trim "${extra:-}")"

  if [[ -n "$extra" || -z "$topic" || ! "$topic" =~ ^[a-zA-Z0-9._-]{1,249}$ || "$topic" == "." || "$topic" == ".." ]]; then
    echo "ERROR: invalid topic name or row format: $line" >&2
    exit 1
  fi

  if [[ ! "$partitions" =~ ^[1-9][0-9]*$ ]]; then
    echo "ERROR: partitions must be a positive integer in row: $line" >&2
    exit 1
  fi

  if [[ "$retention_hours" == "-1" ]]; then
    retention_ms=-1
  elif [[ "$retention_hours" =~ ^[1-9][0-9]*$ ]]; then
    # Keep the conversion inside the signed 64-bit range used by Kafka's long value.
    if (( ${#retention_hours} > 13 )) || (( 10#$retention_hours > 2562047788015 )); then
      echo "ERROR: retention_hours is too large in row: $line" >&2
      exit 1
    fi
    retention_ms=$((10#$retention_hours * 3600000))
  else
    echo "ERROR: retention_hours must be a positive integer or -1 in row: $line" >&2
    exit 1
  fi

  if [[ "$cleanup_policy" != "delete" && "$cleanup_policy" != "compact" ]]; then
    echo "ERROR: cleanup_policy must be 'delete' or 'compact' in row: $line" >&2
    exit 1
  fi

  echo "Ensuring topic '$topic' (partitions=$partitions, RF=$REPLICATION_FACTOR)"
  "$KAFKA_TOPICS" \
    --bootstrap-server "$BOOTSTRAP_SERVER" \
    --create --if-not-exists \
    --topic "$topic" \
    --partitions "$partitions" \
    --replication-factor "$REPLICATION_FACTOR"

  # Reconcile mutable topic settings at every start.
  "$KAFKA_CONFIGS" \
    --bootstrap-server "$BOOTSTRAP_SERVER" \
    --entity-type topics \
    --entity-name "$topic" \
    --alter \
    --add-config "retention.ms=$retention_ms,cleanup.policy=$cleanup_policy"

  processed=$((processed + 1))
done < "$TOPICS_FILE"

[[ "$processed" -gt 0 ]] || {
  echo "ERROR: no topic definitions found in $TOPICS_FILE" >&2
  exit 1
}

echo "Kafka topic initialization completed ($processed topic definitions)."
