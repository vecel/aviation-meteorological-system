from pathlib import Path

import numpy as np
import pandas as pd

DATA_FOLDER_PATH = Path("./app/data")
__all__ = ["get_locations_data"]


def get_locations_data(
    data_folder_path: Path = DATA_FOLDER_PATH,
    raw_locations_filename: str = "locations.csv",
    locations_filename: str = "locations_info.csv",
    sensor_start_index: int = 3,
    n_sensors: int = 3,
) -> pd.DataFrame:
    """Load processed location metadata or build it from raw location data.

    If a pre-processed locations file already exists in ``data_folder_path``, it is
    loaded directly. Otherwise, the raw locations CSV is read, validated for
    duplicate sensor IDs across the configured sensor columns, enriched with
    status and last-measurement columns, and returned.

    Args:
        data_folder_path: Directory containing the raw and processed CSV files.
        raw_locations_filename: Filename of the raw locations CSV file.
        locations_filename: Filename of the pre-processed locations CSV file.
        sensor_start_index: Zero-based column index where sensor ID columns begin
            in the raw locations table. Must be non-negative.
        n_sensors: Number of sensor columns to inspect starting from
            ``sensor_start_index``. Must be positive.

    Returns:
        pd.DataFrame: DataFrame containing location metadata and sensor status
            columns.

    Raises:
        ValueError: If ``sensor_start_index`` is negative, ``n_sensors`` is not
            positive, or the raw locations table does not contain enough columns
            for the requested sensor slice.
        FileNotFoundError: If neither ``locations_filename`` nor
            ``raw_locations_filename`` exists in ``data_folder_path``.
        RuntimeError: If duplicate non-null sensor IDs are found across the
            selected sensor columns.
        pd.errors.EmptyDataError: If an existing CSV file is empty or malformed.
    """
    if sensor_start_index < 0:
        raise ValueError(
            f"sensor_start_index must be non-negative, got {sensor_start_index}."
        )
    if n_sensors <= 0:
        raise ValueError(f"n_sensors must be greater than 0, got {n_sensors}.")

    data_folder_path = Path(data_folder_path)
    raw_locations_path = data_folder_path / raw_locations_filename
    locations_path = data_folder_path / locations_filename

    if locations_path.is_file():
        return pd.read_csv(locations_path)

    if raw_locations_path.is_file():
        locations = pd.read_csv(raw_locations_path)
        sensor_end_index = sensor_start_index + n_sensors

        if len(locations.columns) < sensor_end_index:
            raise ValueError(
                f"Expected at least {sensor_end_index} columns in "
                f"'{raw_locations_path}', but found {len(locations.columns)}."
            )

        sensor_columns = locations.columns[sensor_start_index:sensor_end_index]
        sensor_values = np.concatenate(
            [locations[col].to_numpy() for col in sensor_columns]
        )

        unique_ids, counts = np.unique(sensor_values, return_counts=True)
        duplicates = unique_ids[counts > 1]

        if np.issubdtype(duplicates.dtype, np.floating):
            duplicates = duplicates[~np.isnan(duplicates)]
        else:
            duplicates = duplicates[pd.notna(duplicates)]

        if duplicates.size > 0:
            raise RuntimeError(
                f"Duplicate sensor IDs encountered: {duplicates.tolist()}"
            )

        locations["IsActive"] = True
        for sensor_col in sensor_columns:
            locations[f"LastMeasurement({sensor_col})"] = None
            locations[f"IsActive({sensor_col})"] = pd.notna(locations[sensor_col])

        return locations

    raise FileNotFoundError(
        f"Neither processed file '{locations_path}' nor raw file "
        f"'{raw_locations_path}' was found."
    )