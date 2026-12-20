from io import TextIOWrapper
from urllib.request import urlopen

import numpy as np

__all__ = ["load_grid_axes"]


def load_grid_axes(grid_url : str):
    """
    Load and validate grid axes.

    This function performs exactly one WebHDFS OPEN request.
    It should be called on the Spark driver, never inside a UDF.
    """
    response = urlopen(grid_url, timeout=30)

    with TextIOWrapper(response, encoding="utf-8-sig") as file:
        if file.readline().strip() != "grid_id,latitude,longitude":
            raise ValueError(f"{grid_url}: expected grid_id,latitude,longitude.")

        points = np.loadtxt(file, delimiter=",", ndmin=2)

    if (
        (points.size == 0) or
        (points.ndim != 2) or
        (points.shape[1] != 3) or
        (not np.isfinite(points).all())
    ):
        raise ValueError(f"{grid_url}: expected finite IDs and coordinates.")

    ids, lat, lon = points.T

    latitudes = np.unique(lat)
    longitudes = np.unique(lon)

    if not (
        (-90 <= latitudes[0] <= latitudes[-1] <= 90) and
        (-180 <= longitudes[0] <= longitudes[-1] <= 180)
    ):
        raise ValueError(f"{grid_url}: coordinates outside EPSG:4326 bounds.")

    if (
        (len(latitudes) * len(longitudes) != len(ids)) or 
        (not np.array_equal(ids, np.arange(1, len(ids) + 1))) or 
        (not np.array_equal(lat, np.repeat(latitudes, len(longitudes)))) or
        (not np.array_equal(lon, np.tile(longitudes, len(latitudes))))
    ):
        raise ValueError(
            f"{grid_url}: expected a complete grid numbered "
            "eastward, then northward."
        )

    steps = np.concatenate((np.diff(latitudes), np.diff(longitudes)))

    if steps.size and (not np.allclose(steps, steps[0], rtol=1e-9, atol=1e-12)):
        raise ValueError(f"{grid_url}: expected the same regular step on both axes.")

    return (
        np.asarray(latitudes, dtype=np.float64),
        np.asarray(longitudes, dtype=np.float64),
    )