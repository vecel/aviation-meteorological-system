from pathlib import Path
from typing import Dict, List, Optional

import logging
import pandas as pd

from openaq.core.responses import Location, Sensor

from ..._build_logger import build_logger

__all__ = ["process_locations"]


def __extract_sensor_param_ids(
    sensors: Optional[List[Sensor]],
    location_id: Optional[int],
    logger: logging.Logger,
) -> Dict[int, int]:
    """Return valid parameter IDs present on a location's sensors."""
    found_ids: Dict[int, int] = dict()
    if not sensors:
        logger.debug("Location %s has no sensors.", location_id)
        return found_ids

    for sensor in sensors:
        param = getattr(sensor, "parameter", None)
        if param is None:
            logger.debug("Location %s has a sensor without 'parameter'; skipping.", location_id)
            continue


        try:
            param_id = getattr(param, "id", None)
            sensor_id = getattr(sensor, "id", None)
            if (param_id is not None) and (sensor_id is not None):
                found_ids[param_id] = sensor.id

        except Exception as exc:
            logger.warning(
                "Failed reading parameter ID for location %s, sensor %s: %s",
                location_id,
                sensor,
                exc,
            )

    return found_ids



def __handle_sensors(
    sensors: Optional[List[Sensor]],
    demanded_id: List[int],
    location_id: Optional[int],
    logger: logging.Logger,
) -> List[Optional[int]]:
    """Return boolean flags indicating presence of each demanded parameter ID."""
    ids = __extract_sensor_param_ids(sensors, location_id, logger)
    id_set = set(ids)
    return [ids.get(param_id, None) for param_id in demanded_id]



def process_locations(
    locations: List[Location],
    max_longitude: float = 30.0,
    min_longitude: float = -10.0,
    max_latitude: float = 65.0,
    min_latitude: float = 35.0,
    demanded_id: List[int] = [1, 2, 5],
    demanded_names: List[str] = ["pm10", "pm25", "no2"],
    log_path: Optional[Path] = None,
    verbose: bool = False,
) -> pd.DataFrame:
    """Filter locations by bounding box and build a wide table of demanded parameters.

    Logs progress, warnings, and errors to ``stdout`` and optionally appends them to
    ``log_path``, making it suitable for containerized runs such as Docker.

    Args:
        locations: Candidate ``Location`` objects to filter and inspect.
        max_longitude: Upper longitude bound (inclusive).
        min_longitude: Lower longitude bound (inclusive).
        max_latitude: Upper latitude bound (inclusive).
        min_latitude: Lower latitude bound (inclusive).
        demanded_id: Parameter IDs to check across each location's sensors.
        demanded_names: Column names corresponding to each ID in ``demanded_id``.
        log_path: Optional path to a log file where log records are appended.
        verbose: When ``True``, enables ``DEBUG``-level logging details.

    Returns:
        DataFrame with ``LocationID``, ``Lontitude``, ``Latitude``, and boolean
        columns for each requested parameter.
    """
    logger = build_logger(
        name="openaq.process_locations",
        log_path=log_path,
        verbose=verbose,
    )

    columns = ["LocationID", "Longitude", "Latitude"] + list(demanded_names)

    if len(demanded_id) != len(demanded_names):
        logger.error(
            "Length mismatch between demanded_id (%d) and demanded_names (%d).",
            len(demanded_id),
            len(demanded_names),
        )
        return pd.DataFrame(columns=columns)

    logger.info("Starting location filtering for %d locations.", len(locations))
    logger.debug(
        "Bounding box: lat=[%.4f, %.4f], lon=[%.4f, %.4f]; demanded_id=%s",
        min_latitude,
        max_latitude,
        min_longitude,
        max_longitude,
        demanded_id,
    )

    filtered: List[Location] = []
    missing_coords = 0
    demanded_set = set(demanded_id)

    for loc in locations:
        loc_id = getattr(loc, "id", None)
        coords = getattr(loc, "coordinates", None)

        if (
            coords is None
            or getattr(coords, "latitude", None) is None
            or getattr(coords, "longitude", None) is None
        ):
            missing_coords += 1
            logger.debug("Skipping location %s due to missing coordinates.", loc_id)
            continue

        if not ((min_latitude <= coords.latitude <= max_latitude) and (min_longitude <= coords.longitude <= max_longitude)):
            continue

        sensor_ids = __extract_sensor_param_ids(getattr(loc, "sensors", None), loc_id, logger)
        if any(param_id in demanded_set for param_id in sensor_ids):
            filtered.append(loc)


    if missing_coords > 0:
        logger.info("Skipped %d locations with missing coordinates.", missing_coords)

    logger.info(
        "Filtered %d locations matching bounds and demanded parameters.",
        len(filtered),
    )

    wide = []
    for idx, loc in enumerate(filtered, start=1):
        loc_id = getattr(loc, "id", None)
        coords = loc.coordinates

        if verbose and (idx == 1 or idx % 500 == 0 or idx == len(filtered)):
            logger.debug("Building row %d/%d (LocationID=%s).", idx, len(filtered), loc_id)

        try:
            row = [
                loc_id,
                coords.longitude,
                coords.latitude,
            ] + __handle_sensors(getattr(loc, "sensors", None), demanded_id, loc_id, logger)
            wide.append(row)
        except Exception as exc:
            logger.error("Failed building row for LocationID=%s: %s", loc_id, exc)

    df = pd.DataFrame(data=wide, columns=columns)
    logger.info("Finished processing locations; produced DataFrame with %d rows.", df.shape[0])

    return df