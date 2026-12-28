from typing import Optional
from pathlib import Path

import logging
import sys

__all__ = ["build_logger"]


def build_logger(
    name: str,
    log_path: Optional[Path] = None,
    verbose: bool = False,
) -> logging.Logger:
    """
    Build and return a logger writing to stdout and optionally to a file.

    Designed for containerized runs (such as Docker) where logs should appear on
    ``stdout`` while also persisting to a mounted path when ``log_path`` is set.

    Args:
        log_path: Target file path for log output. Parent directories are created
            automatically if they do not exist, and records are appended.
        verbose: When ``True``, sets log level to ``DEBUG``; otherwise ``INFO``.
        name: Logger name passed to ``logging.getLogger``.

    Returns:
        Configured ``logging.Logger`` instance without handler duplication.
    """
    logger = logging.getLogger(name)
    level = logging.DEBUG if verbose else logging.INFO
    logger.setLevel(level)
    logger.propagate = False

    if logger.hasHandlers():
        logger.handlers.clear()

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setLevel(level)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    if log_path is not None:
        target_path = Path(log_path)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(target_path, mode="a", encoding="utf-8")
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger