from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

from openaq import OpenAQ
import numpy as np
import pandas as pd

from toolkit import build_logger, write_csv_safely
from toolkit.api._parameters import API_KEY, LATITUDE_LIMITS, LONGITUDE_LIMITS
from toolkit.api.measurements import fetch_and_process_sensor_data, get_locations_data
from toolkit.api.locations import fetch_locations, process_locations

DATA_FOLDER_PATH = Path("/app/data")
LOCATIONS_CSV = DATA_FOLDER_PATH / "locations.csv"
LOCATIONS_INFO_CSV = DATA_FOLDER_PATH / "locations_info.csv"
LOCATIONS_LOG_PATH = Path("/app/logs/locations.log")
FILES_OUTPUT_DIR = Path("/app/data/output")

DATA_FROM = datetime(2010, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
FLUSH_AFTER_N_UPDATES = 5
N_SENSORS = 3
SENSORS_START_INDEX = 3
MAX_REQUESTS_PER_HOUR = 2000
TIME_PER_REQUEST = 3600 / MAX_REQUESTS_PER_HOUR

def refresh_locations_once(logger) -> None:
    """Fetch and persist location metadata once before starting the ingestion loop.

    Args:
        logger: Configured logger instance used to record progress and errors.
    """
    logger.info("Fetching and saving locations metadata before starting ingestion loop")

    locations = fetch_locations(
        api_key=API_KEY,
        log_path=LOCATIONS_LOG_PATH,
        verbose=False,
    )
    df = process_locations(
        locations=locations,
        max_latitude=LATITUDE_LIMITS[1],
        min_latitude=LATITUDE_LIMITS[0],
        max_longitude=LONGITUDE_LIMITS[1],
        min_longitude=LONGITUDE_LIMITS[0],
        log_path=LOCATIONS_LOG_PATH,
        verbose=False,
    )
    write_csv_safely(
        df=df,
        target_path=LOCATIONS_CSV,
        log_path=LOCATIONS_LOG_PATH,
        verbose=False,
        logger=logger,
    )

    logger.info("Locations metadata saved to %s (%d rows)", LOCATIONS_CSV, len(df))



def _resolve_start_datetime(last_measurement: pd.Timestamp, default_start: datetime) -> datetime:
    """Resolve the next query start timestamp from the last recorded measurement.

    Args:
        last_measurement: Raw value read from the ``LastMeasurement(...)`` column.
        default_start: Fallback UTC timestamp used when no prior measurement exists.

    Returns:
        datetime: Timezone-aware UTC start timestamp shifted by 60 minutes when a
            previous measurement timestamp is available.
    """
    if pd.isna(last_measurement):
        return default_start

    last_dt = pd.to_datetime(last_measurement, utc=True).to_pydatetime()
    return last_dt + timedelta(minutes=60)



def _write_batch_atomic(df: pd.DataFrame, output_dir: Path, prefix : str = '') -> Path:
    """Write a DataFrame to CSV using a hidden temp file and atomic rename.

    Ensures the destination directory exists, writes the DataFrame without index
    to a dot-prefixed temporary file (`<output_dir>/.<name>.csv`), and atomically
    replaces the final CSV file. Writing to a hidden temporary file before renaming
    prevents another thread or worker from reading a partially written file.

    Args:
        df: Measurement batch ready for export.
        output_dir: Destination directory for output CSV files. Created if it
            does not already exist.
        prefix: Optional filename prefix prepended with an underscore
            (`{prefix}_{timestamp}_{uuid}.csv`) when non-empty. Defaults to ''.

    Returns:
        Path: Final path of the published CSV file.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp_str = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H-%M-%S")
    unique_suffix = uuid4().hex[:8]
    final_name = f"{timestamp_str}_{unique_suffix}.csv"
    if prefix:
        final_name = f'{prefix}_{final_name}'

    temp_path = output_dir / f".{final_name}"
    final_path = output_dir / final_name

    df.to_csv(temp_path, index=False)
    temp_path.replace(final_path)
    return final_path



@dataclass
class IngestionState:
    """In-memory state preserved across repeated ingestion cycles."""

    locations_info: pd.DataFrame



def run_ingestions(logger, state: IngestionState) -> None:
    """Run a single ingestion cycle using in-memory location metadata state.

    Iterates over configured locations and active sensor columns, queries OpenAQ
    from the last recorded timestamp (or ``DATA_FROM``), updates ``state.locations_info``
    in memory, publishes non-empty CSV batches atomically, and paces requests.

    Args:
        logger: Configured logger instance used to record progress and errors.
        state: Mutable in-memory state holding ``locations_info`` across cycles.
    """
    client = OpenAQ(API_KEY)
    locations_info = state.locations_info

    sensor_columns = locations_info.columns[SENSORS_START_INDEX : SENSORS_START_INDEX + N_SENSORS]
    logger.debug("Starting ingestion cycle across %d location rows", len(locations_info))

    counter = 0

    for row_idx, location_info in locations_info.iterrows():
        location_id = location_info.get("LocationID", row_idx)

        for sensor_col in sensor_columns:
            raw_sensor_id = location_info[sensor_col]
            is_active_col = f"IsActive({sensor_col})"
            is_active = bool(location_info.get(is_active_col, True))

            if pd.isna(raw_sensor_id) or not is_active:
                logger.debug(
                    "Skipping location=%s column=%s (sensor_id=%s, is_active=%s)",
                    location_id,
                    sensor_col,
                    raw_sensor_id,
                    is_active,
                )
                continue

            sensor_id = int(raw_sensor_id)
            last_measurement_col = f"LastMeasurement({sensor_col})"
            datetime_from = _resolve_start_datetime(
                last_measurement=location_info[last_measurement_col],
                default_start=DATA_FROM,
            )

            logger.info(
                "Fetching data for location=%s sensor_id=%d (%s) from %s",
                location_id,
                sensor_id,
                sensor_col,
                datetime_from.isoformat(),
            )

            request_start = monotonic()
            try:
                response = fetch_and_process_sensor_data(
                    sensor_id=sensor_id,
                    client=client,
                    datetime_from=datetime_from,
                )
            except Exception:
                logger.exception(
                    "Failed to fetch measurements for location=%s sensor_id=%d",
                    location_id,
                    sensor_id,
                )
                elapsed = monotonic() - request_start
                sleep_time = TIME_PER_REQUEST - elapsed
                if sleep_time > 0:
                    sleep(sleep_time)
                continue

            last_measurements_datetime = response["results_to_datetime"]
            results: pd.DataFrame = response["results"]

            if results.empty:
                logger.info(
                    "No new measurements for location=%s sensor_id=%d; marking %s as inactive",
                    location_id,
                    sensor_id,
                    is_active_col,
                )
                locations_info.loc[row_idx, is_active_col] = False
                counter += 1
            else:
                original_cols = list(results.columns)
                results["LocationID"] = location_info["LocationID"]
                results["Longitude"] = location_info["Longitude"]
                results["Latitude"] = location_info["Latitude"]
                results["SensorID"] = sensor_id
                results = results.loc[
                    :, ["LocationID", "Longitude", "Latitude", "SensorID"] + original_cols
                ]

                try:
                    published_path = _write_batch_atomic(results, FILES_OUTPUT_DIR, prefix=sensor_col)
                    
                except Exception:
                    logger.exception(
                        "Failed to write output CSV for location=%s sensor_id=%d",
                        location_id,
                        sensor_id,
                    )
                else:
                    locations_info.loc[row_idx, last_measurement_col] = last_measurements_datetime
                    counter += 1

                    logger.info(
                        "Published %d rows for location=%s sensor_id=%d to %s (new_last_measurement=%s)",
                        len(results),
                        location_id,
                        sensor_id,
                        published_path,
                        last_measurements_datetime,
                    )

            if counter >= FLUSH_AFTER_N_UPDATES:
                logger.info(
                    "Flushing locations state after %d updates to %s (%d rows)",
                    counter,
                    LOCATIONS_INFO_CSV,
                    len(locations_info),
                )

                try:
                    locations_info.to_csv(LOCATIONS_INFO_CSV, index=False)
                except Exception:
                    logger.exception(
                        "Failed to flush locations state to %s",
                        LOCATIONS_INFO_CSV,
                    )
                else:
                    counter = 0
                    logger.debug(
                        "Locations state flushed to %s; reset update counter to 0",
                        LOCATIONS_INFO_CSV,
                    )

            elapsed = monotonic() - request_start
            sleep_time = TIME_PER_REQUEST - elapsed
            if sleep_time > 0:
                logger.debug("Sleeping %.2fs to respect rate limit", sleep_time)
                sleep(sleep_time)

    logger.info("Finished ingestion cycle")


def main() -> None:
    """Initialize locations once, load state into memory, and run ingestion continuously."""
    app_logger = build_logger(name="openaq_ingestion", verbose=False)

    try:
        initial_locations = get_locations_data(
            data_folder_path=DATA_FOLDER_PATH,
            raw_locations_filename=LOCATIONS_CSV.name,
            n_sensors=N_SENSORS,
            sensor_start_index=SENSORS_START_INDEX,
        )
    except Exception as e:
        app_logger.exception(
            "Failed to load initial locations from %s (%s); refreshing locations metadata",
            DATA_FOLDER_PATH / LOCATIONS_CSV.name,
            e,
        )
        refresh_locations_once(app_logger)
        app_logger.info(
            "Retrying initial locations load from %s",
            DATA_FOLDER_PATH / LOCATIONS_CSV.name,
        )
        initial_locations = get_locations_data(
            data_folder_path=DATA_FOLDER_PATH,
            raw_locations_filename=LOCATIONS_CSV.name,
            n_sensors=N_SENSORS,
            sensor_start_index=SENSORS_START_INDEX,
        )

    app_logger.info("Loaded %d location rows into memory", len(initial_locations))

    # 2. Load locations_info once and keep it in memory across cycles
    
    

    state = IngestionState(locations_info=initial_locations)

    # 3. Continuous ingestion loop reusing in-memory state
    while True:
        run_ingestions(app_logger, state)


if __name__ == "__main__":
    main()