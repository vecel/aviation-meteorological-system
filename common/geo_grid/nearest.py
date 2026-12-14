"""Match positions to the grid CSV using geodesic distance on WGS 84."""

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from pyproj import Geod

CONFIG = Path(__file__).with_name("grid_config.json")
GEOD = Geod(ellps="WGS84")


def _load_axes(config_path):
    """Read the CSV once. Validate the layout used to calculate grid IDs."""
    with config_path.open(encoding="utf-8") as file:
        config = json.load(file)

    if config["crs"] != "EPSG:4326":
        raise ValueError("nearest_grid_points expects EPSG:4326 coordinates.")

    grid_path = config_path.parent / config["grid_path"]
    with grid_path.open(encoding="utf-8-sig") as file:
        if file.readline().strip() != "grid_id,latitude,longitude":
            raise ValueError(f"{grid_path}: expected grid_id,latitude,longitude.")
        points = np.loadtxt(file, delimiter=",", ndmin=2)

    if not len(points) or points.shape[1] != 3 or not np.isfinite(points).all():
        raise ValueError(f"{grid_path}: expected finite IDs and coordinates.")

    ids, lat, lon = points.T
    latitudes = np.unique(lat)
    longitudes = np.unique(lon)

    if not (
        -90 <= latitudes[0] <= latitudes[-1] <= 90
        and -180 <= longitudes[0] <= longitudes[-1] <= 180
    ):
        raise ValueError(f"{grid_path}: coordinates outside the EPSG:4326 bounds.")

    if (
        len(latitudes) * len(longitudes) != len(ids)
        or not np.array_equal(ids, np.arange(1, len(ids) + 1))
        or not np.array_equal(lat, np.repeat(latitudes, len(longitudes)))
        or not np.array_equal(lon, np.tile(longitudes, len(latitudes)))
    ):
        raise ValueError(
            f"{grid_path}: expected a complete grid numbered eastward, then northward."
        )

    steps = np.concatenate((np.diff(latitudes), np.diff(longitudes)))
    if steps.size and not np.allclose(steps, steps[0], rtol=1e-9, atol=1e-12):
        raise ValueError(f"{grid_path}: expected the same regular step on both axes.")

    return latitudes, longitudes


LAT, LON = _load_axes(CONFIG)
SIZE = len(LAT) * len(LON)


def _distance_m(lat, lon, nodes):
    """Return distances in metres. Internal node 0 corresponds to CSV grid_id 1."""
    rows, cols = np.divmod(nodes, len(LON))
    lon = np.broadcast_to(lon, nodes.shape)
    lat = np.broadcast_to(lat, nodes.shape)

    # Geod.inv takes longitude first and returns two azimuths and a distance.
    _, _, meters = GEOD.inv(
        lon.ravel(),
        lat.ravel(),
        LON[cols].ravel(),
        LAT[rows].ravel(),
    )
    return np.asarray(meters).reshape(nodes.shape)


def _position(values, axis):
    """Map degrees to a fractional row or column on a uniformly spaced axis."""
    if len(axis) == 1:
        return np.zeros_like(values)
    return (values - axis[0]) * ((len(axis) - 1) / (axis[-1] - axis[0]))


def _nearest_one(lat, lon):
    """Check up to six local nodes per position without building a spatial index."""
    # The two bracketing meridians contain the closest longitude in each row.
    # A row 1.5 latitude steps away is already farther than a rounded node
    # (reachable in at most half a step on each axis).
    row = np.rint(_position(lat, LAT)).astype(int)
    rows = np.clip(row[:, None] + [-1, 0, 1], 0, len(LAT) - 1)

    left = np.floor(_position(lon, LON)).astype(int)
    cols = np.clip(left[:, None] + [0, 1], 0, len(LON) - 1)

    nodes = (rows[:, :, None] * len(LON) + cols[:, None, :]).reshape(-1, 6)
    meters = _distance_m(lat[:, None], lon[:, None], nodes)

    # Candidates are in ascending ID order. Keep the first on numerical ties.
    best = meters.round(6).argmin(axis=1)
    batch = np.arange(len(lat))
    return nodes[batch, best] + 1, meters[batch, best]


def _unit_xyz(lat, lon):
    """Convert degrees to unit-sphere coordinates for candidate selection."""
    lat = np.deg2rad(lat)
    lon = np.deg2rad(lon)
    return np.column_stack((
        np.cos(lat) * np.cos(lon),
        np.cos(lat) * np.sin(lon),
        np.sin(lat),
    ))


@lru_cache(maxsize=1)
def _index():
    """Build the candidate index on first use and reuse it across batches."""
    from scipy.spatial import cKDTree

    lat = np.repeat(LAT, len(LON))
    lon = np.tile(LON, len(LAT))
    return cKDTree(_unit_xyz(lat, lon))


def _nearest_k(lat, lon, k):
    """Select candidates by bounding radius, then rank them by WGS 84 distance."""
    tree = _index()
    xyz = _unit_xyz(lat, lon)

    chord = tree.query(xyz, k=[k])[0][:, 0]
    angle = 2 * np.arcsin(np.clip(chord / 2, 0, 1))

    # For spherical angle t, WGS 84 distance lies between (b²/a)*t
    # and (a²/b)*t. Their ratio bounds the search radius for an exact top k.
    max_angle = np.minimum(np.pi, angle * (GEOD.a / GEOD.b) ** 3)
    radius = 2 * np.sin(max_angle / 2) + 1e-12
    candidates = tree.query_ball_point(xyz, radius)

    ids = np.empty((len(lat), k), dtype=np.int64)
    distances = np.empty((len(lat), k))

    for i, group in enumerate(candidates):
        nodes = np.asarray(group, dtype=np.int64)
        meters = _distance_m(lat[i], lon[i], nodes)
        order = np.lexsort((nodes, meters.round(6)))[:k]

        ids[i] = nodes[order] + 1
        distances[i] = meters[order]

    return ids, distances


def nearest_grid_points(
    latitude,
    longitude,
    k=1,
    *,
    return_distance=False,
    max_distance_km=None,
):
    """Find the k nearest grid points by horizontal WGS 84 distance.

    latitude, longitude: degrees, either two scalars or two 1-D arrays of
        equal length. Entry i in each array describes the same position.
    k: neighbours per position, ordered by distance then ID (ties to 1 µm).
    return_distance: return (grid_ids, distances_km) when True.
    max_distance_km: optional inclusive cutoff applied to each neighbour.

    A scalar position returns one ID for k=1 or k IDs for k>1. A batch of
    m positions returns shape (m,) or (m, k). Missing, outside or too-distant
    matches have ID -1 and distance NaN. The CSV is loaded once per process.
    """
    lat = np.asarray(latitude, dtype=float)
    lon = np.asarray(longitude, dtype=float)

    if lat.shape != lon.shape or lat.ndim > 1:
        raise ValueError("Pass two scalars or two equal-length 1-D arrays.")

    integer_k = isinstance(k, (int, np.integer)) and not isinstance(k, (bool, np.bool_))
    if not integer_k or not 1 <= k <= SIZE:
        raise ValueError(f"k must be an integer from 1 to {SIZE}.")

    if max_distance_km is not None and not (
        np.isfinite(max_distance_km) and max_distance_km >= 0
    ):
        raise ValueError("max_distance_km must be finite and nonnegative.")

    shape = lat.shape if k == 1 else (*lat.shape, k)
    lat, lon = lat.ravel(), lon.ravel()

    valid = np.flatnonzero(
        (LAT[0] <= lat) & (lat <= LAT[-1])
        & (LON[0] <= lon) & (lon <= LON[-1])
    )

    ids = np.full((len(lat), k), -1, dtype=np.int64)
    km = np.full((len(lat), k), np.nan)
    regional = LAT[0] > -90 and LAT[-1] < 90 and LON[-1] - LON[0] < 180

    # Limit temporary candidate arrays when processing whole flight tracks.
    block_size = max(1, min(16384, 100000 // k))
    for start in range(0, len(valid), block_size):
        idx = valid[start:start + block_size]

        if k == 1 and regional:
            found, meters = _nearest_one(lat[idx], lon[idx])
        else:
            found, meters = _nearest_k(lat[idx], lon[idx], k)

        ids[idx] = found.reshape(-1, k)
        km[idx] = meters.reshape(-1, k) / 1000

    if max_distance_km is not None:
        too_far = km > max_distance_km
        ids[too_far] = -1
        km[too_far] = np.nan

    ids, km = ids.reshape(shape), km.reshape(shape)
    if shape == ():
        ids, km = ids.item(), km.item()

    return (ids, km) if return_distance else ids