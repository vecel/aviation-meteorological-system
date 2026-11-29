from __future__ import annotations

from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from ._build_logger import build_logger
from ._write_csv_safely import write_csv_safely

__all__ = ["generate_grid_points"]


def generate_grid_points(
    lon_min: float = -10.0,
    lon_max: float = 30.0,
    lat_min: float = 35.0,
    lat_max: float = 60.0,
    step: float = 0.1,
    output_file: Path = Path("grid_points.csv"),
    log_path: Optional[Path] = None,
    verbose: bool = False,
) -> pd.DataFrame:
    """Generate a regular coordinate grid and save it to a CSV file.

    Builds a Cartesian grid across the specified longitude and latitude bounds
    including upper boundary points within half a step, writes the result
    safely to ``output_file``, and returns the generated ``pandas.DataFrame``.

    Args:
        lon_min: Lower longitude bound in degrees.
        lon_max: Upper longitude bound in degrees.
        lat_min: Lower latitude bound in degrees.
        lat_max: Upper latitude bound in degrees.
        step: Grid spacing in degrees for both longitude and latitude.
        output_file: Destination path for the generated CSV file.
        log_path: Optional path to a log file where log records are appended.
        verbose: When ``True``, enables ``DEBUG``-level logging details.

    Returns:
        DataFrame with ``PointKey``, ``Longtitude``, and ``Langtitude`` columns.
    """
    logger = build_logger(
        name="openaq.generate_grid_points",
        log_path=log_path,
        verbose=verbose,
    )

    columns = ["PointKey", "Longtitude", "Langtitude"]
    target_path = Path(output_file)

    if step <= 0:
        logger.error("Invalid grid step (%.6f); must be greater than 0.", step)
        return pd.DataFrame(columns=columns)

    if lon_min > lon_max or lat_min > lat_max:
        logger.error(
            "Invalid bounding box: lon=[%.4f, %.4f], lat=[%.4f, %.4f].",
            lon_min,
            lon_max,
            lat_min,
            lat_max,
        )
        return pd.DataFrame(columns=columns)

    logger.info(
        "Generating grid points for lon=[%.4f, %.4f], lat=[%.4f, %.4f] with step=%.6f.",
        lon_min,
        lon_max,
        lat_min,
        lat_max,
        step,
    )
    if log_path is not None:
        logger.debug("Logging to file: %s", Path(log_path))

    # Include upper bounds using a half-step margin to avoid floating-point boundary misses
    longitudes = np.arange(lon_min, lon_max + step / 2, step)
    latitudes = np.arange(lat_min, lat_max + step / 2, step)
    logger.debug(
        "Grid axes prepared: %d longitudes x %d latitudes (%d total points).",
        len(longitudes),
        len(latitudes),
        len(longitudes) * len(latitudes),
    )

    rows = []
    point_id = 1
    for lat in latitudes:
        lat_val = round(float(lat), 6)
        for lon in longitudes:
            lon_val = round(float(lon), 6)
            rows.append((point_id, lon_val, lat_val))
            point_id += 1

    df = pd.DataFrame(rows, columns=columns)
    logger.info("Generated %d grid points; writing to %s.", len(df), target_path)

    # Persist via atomic replace and retries in case another process is reading the CSV
    write_csv_safely(
        df=df,
        target_path=target_path,
        log_path=log_path,
        verbose=verbose,
        logger=logger,
    )

    return df