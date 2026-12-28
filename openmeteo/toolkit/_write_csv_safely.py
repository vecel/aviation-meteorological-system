from __future__ import annotations

import logging
import os
import tempfile
import time
from pathlib import Path
from typing import Optional

import pandas as pd

from ._build_logger import build_logger

__all__ = ["write_csv_safely"]

CSV_WRITE_RETRIES = 5
CSV_RETRY_DELAY_SECONDS = 2.0


def write_csv_safely(
    df: pd.DataFrame,
    target_path: Path,
    log_path: Optional[Path] = None,
    verbose: bool = False,
    retries: int = CSV_WRITE_RETRIES,
    retry_delay: float = CSV_RETRY_DELAY_SECONDS,
    logger: Optional[logging.Logger] = None,
) -> None:
    """Write a DataFrame to CSV atomically with retries on file access errors.

    Writes data to a temporary file in the target directory first and replaces
    ``target_path`` via ``os.replace`` so downstream readers never see a partially
    written file. Retries on ``PermissionError`` when another process locks or
    reads the destination file.

    Args:
        df: DataFrame to serialize as CSV.
        target_path: Destination CSV file path.
        log_path: Optional path to a log file when ``logger`` is not provided.
        verbose: When ``True``, enables ``DEBUG``-level logging details.
        retries: Maximum number of write attempts before raising an error.
        retry_delay: Delay in seconds between retry attempts.
        logger: Optional preconfigured logger instance.
    """
    active_logger = logger or build_logger(
        name="openaq.write_csv",
        log_path=log_path,
        verbose=verbose,
    )

    dest = Path(target_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    active_logger.debug("Preparing to write %d rows to %s.", len(df), dest)

    for attempt in range(1, retries + 1):
        tmp_path: Optional[Path] = None
        try:
            # Write to a temporary file in the same directory to keep os.replace atomic
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="",
                dir=dest.parent,
                prefix=f".{dest.name}.",
                suffix=".tmp",
                delete=False,
            ) as tmp_file:
                tmp_path = Path(tmp_file.name)
                df.to_csv(tmp_file, index=False)

            os.replace(tmp_path, dest)
            active_logger.info("Saved %d rows to %s.", len(df), dest)
            return
        except PermissionError as exc:
            # Clean up any leftover temporary file before retrying
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

            if attempt == retries:
                active_logger.error(
                    "File access blocked for %s after %d attempts: %s",
                    dest,
                    retries,
                    exc,
                )
                raise

            active_logger.warning(
                "Target CSV %s is busy/locked (attempt %d/%d); retrying in %.1fs: %s",
                dest,
                attempt,
                retries,
                retry_delay,
                exc,
            )
            time.sleep(retry_delay)
        except Exception:
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise