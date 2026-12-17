"""Upload completed OpenAQ CSV files to Kafka and remove them after broker acknowledgement."""

from kafka import KafkaProducer
from kafka.errors import KafkaError
from pathlib import Path
from time import sleep

import logging
import os

from toolkit import build_logger

FILES_OUTPUT_DIR = Path(os.getenv("FILES_OUTPUT_DIR", "/app/data/output"))
KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "openaq-raw")
POLL_INTERVAL = float(os.getenv("UPLOAD_POLL_INTERVAL", "1"))
RETRY_INTERVAL = float(os.getenv("KAFKA_RETRY_INTERVAL", "5"))
ACK_TIMEOUT = float(os.getenv("KAFKA_ACK_TIMEOUT", "60"))


def create_producer(logger: logging.Logger) -> KafkaProducer:
    """Create a Kafka producer and wait until the configured broker is reachable.

    The broker connection is verified by requesting topic metadata. If the broker
    is unavailable (or the topic metadata cannot be retrieved), the function logs
    the error, waits for ``RETRY_INTERVAL`` seconds, and retries indefinitely.

    Args:
        logger: Configured logger used to record connection attempts and errors.

    Returns:
        KafkaProducer: Producer with idempotence enabled and ``acks="all"``.
    """
    while True:
        producer = None
        try:
            producer = KafkaProducer(
                bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
                acks="all",
                enable_idempotence=True,
                max_block_ms=int(RETRY_INTERVAL * 1000),
                request_timeout_ms=int(ACK_TIMEOUT * 1000),
            )
            partitions = producer.partitions_for(KAFKA_TOPIC)
            if not partitions:
                raise KafkaError(
                    f"Topic {KAFKA_TOPIC!r} is unavailable or has no partitions"
                )

            logger.info(
                "Connected to Kafka broker %s; topic=%s partitions=%s",
                KAFKA_BOOTSTRAP_SERVERS,
                KAFKA_TOPIC,
                sorted(partitions),
            )
            return producer

        except Exception:
            logger.exception(
                "Kafka broker/topic unavailable (%s, topic=%s); retrying in %.1f seconds",
                KAFKA_BOOTSTRAP_SERVERS,
                KAFKA_TOPIC,
                RETRY_INTERVAL,
            )
            if producer is not None:
                producer.close(timeout=5)
            sleep(RETRY_INTERVAL)



def upload_files(producer: KafkaProducer, logger: logging.Logger) -> None:
    """Upload all completed CSV files currently present in the output directory.

    Dot-prefixed temporary files are ignored. Each CSV is sent as one Kafka
    message, with its filename as the message key and its raw bytes as the value.
    A local file is deleted only after Kafka acknowledges the message. Failed
    uploads are logged and left in place for a later retry.

    Args:
        producer: Connected Kafka producer.
        logger: Configured logger used to record upload progress and failures.
    """
    files = sorted(
        path
        for path in FILES_OUTPUT_DIR.glob("*.csv")
        if path.is_file() and (not path.name.startswith("."))
    )

    for path in files:
        try:
            payload = path.read_bytes()
            metadata = producer.send(
                KAFKA_TOPIC,
                key=path.name.encode("utf-8"),
                value=payload,
            ).get(timeout=ACK_TIMEOUT)

            # Remove the local file only after the broker acknowledges the record.
            path.unlink()

            logger.info(
                "Uploaded and removed %s (topic=%s partition=%d offset=%d bytes=%d)",
                path.name,
                metadata.topic,
                metadata.partition,
                metadata.offset,
                len(payload),
            )

        except FileNotFoundError:
            # The file may have been removed by another process.
            logger.debug("File %s no longer exists; skipping", path)

        except Exception:
            logger.exception("Failed to upload %s; keeping file for retry", path)
            # Preserve ordering and avoid repeatedly hitting Kafka for every file
            # while the broker is unavailable.
            break


def main() -> None:
    """Initialize a dedicated logger and continuously upload completed CSV files."""
    logger = build_logger(name="openaq_kafka_uploader", verbose=False)
    FILES_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    logger.info(
        "Starting Kafka uploader: directory=%s topic=%s broker=%s",
        FILES_OUTPUT_DIR,
        KAFKA_TOPIC,
        KAFKA_BOOTSTRAP_SERVERS,
    )

    producer = create_producer(logger)

    try:
        while True:
            upload_files(producer, logger)
            sleep(POLL_INTERVAL)

    except KeyboardInterrupt:
        logger.info("Kafka uploader interrupted; shutting down")

    finally:
        producer.flush(timeout=ACK_TIMEOUT)
        producer.close(timeout=ACK_TIMEOUT)
        logger.info("Kafka uploader stopped")


if __name__ == "__main__":
    main()