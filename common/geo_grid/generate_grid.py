"""Generate the regular EPSG:4326 grid described by grid_config.json."""

import csv
import json
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile

CONFIG = Path(__file__).with_name("grid_config.json")


def _axis(lower, upper, step, limit):
    """Include both endpoints. Decimal keeps a step of 0.1 exact in the CSV."""
    if not -limit <= lower <= upper <= limit:
        raise ValueError(f"Invalid coordinate bounds: {lower} to {upper}")

    intervals, remainder = divmod(upper - lower, step)
    if remainder:
        raise ValueError("step_deg must divide both axis spans exactly.")

    return tuple(lower + i * step for i in range(int(intervals) + 1))


def generate_grid(config_path=CONFIG, output_path=None):
    """Write grid_id, latitude, longitude and return the number of grid points.

    Relative grid_path values are resolved from the JSON file's directory.
    Pass output_path to override the configured destination for a single run.
    IDs start at 1 and increase eastward, then northward.
    """
    config_path = Path(config_path)
    with config_path.open(encoding="utf-8") as file:
        config = json.load(file, parse_float=Decimal, parse_int=Decimal)

    step = config["step_deg"]
    if config["crs"] != "EPSG:4326" or step <= 0:
        raise ValueError("Expected EPSG:4326 and a positive step_deg.")

    latitudes = _axis(config["lat_min"], config["lat_max"], step, 90)
    longitudes = _axis(config["lon_min"], config["lon_max"], step, 180)

    output = (
        config_path.parent / config["grid_path"]
        if output_path is None
        else Path(output_path)
    )
    output.parent.mkdir(parents=True, exist_ok=True)

    # A same-directory temporary file lets readers see only complete grids.
    temp = NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="",
        dir=output.parent,
        delete=False,
    )
    try:
        with temp:
            writer = csv.writer(temp, lineterminator="\n")
            writer.writerow(("grid_id", "latitude", "longitude"))

            for row, lat in enumerate(latitudes):
                for col, lon in enumerate(longitudes):
                    grid_id = 1 + row * len(longitudes) + col
                    writer.writerow((grid_id, lat, lon))

        Path(temp.name).replace(output)
    finally:
        Path(temp.name).unlink(missing_ok=True)

    return len(latitudes) * len(longitudes)


if __name__ == "__main__":
    print(f"Generated {generate_grid():,} grid points.")