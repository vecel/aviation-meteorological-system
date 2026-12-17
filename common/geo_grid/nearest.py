"""Match positions to the grid CSV using geodesic distance on WGS 84."""

import json
import os
from functools import lru_cache
from io import TextIOWrapper
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import urlopen

import numpy as np
from pyproj import Geod

GRID_URL = "http://namenode:9870/webhdfs/v1/reference/geo_grid/v1/grid_points.csv?op=OPEN"
GEOD = Geod(ellps="WGS84")


@lru_cache(maxsize=1)
def _load_axes():
    """Read the CSV once. Validate the layout used to calculate grid IDs."""
    grid_path = GRID_URL
    stream = TextIOWrapper(urlopen(grid_path, timeout=30), encoding="utf-8-sig")

    with stream as file:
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


def _distance_m(lat, lon, nodes):
    """Return distances in metres. Internal node 0 corresponds to CSV grid_id 1."""
    lat_axis, lon_axis = _load_axes()
    rows, cols = np.divmod(nodes, len(lon_axis))
    lon = np.broadcast_to(lon, nodes.shape)
    lat = np.broadcast_to(lat, nodes.shape)

    # Geod.inv takes longitude first and returns two azimuths and a distance.
    _, _, meters = GEOD.inv(
        lon.ravel(),
        lat.ravel(),
        lon_axis[cols].ravel(),
        lat_axis[rows].ravel(),
    )
    return np.asarray(meters).reshape(nodes.shape)


def _position(values, axis):
    """Map degrees to a fractional row or column on a uniformly spaced axis."""
    if len(axis) == 1:
        return np.zeros_like(values)
    return (values - axis[0]) * ((len(axis) - 1) / (axis[-1] - axis[0]))


def _nearest_one(lat, lon):
    """Check up to six local nodes per position without building a spatial index."""
    lat_axis, lon_axis = _load_axes()

    row = np.rint(_position(lat, lat_axis)).astype(int)
    rows = np.clip(row[:, None] + [-1, 0, 1], 0, len(lat_axis) - 1)

    left = np.floor(_position(lon, lon_axis)).astype(int)
    cols = np.clip(left[:, None] + [0, 1], 0, len(lon_axis) - 1)

    nodes = (rows[:, :, None] * len(lon_axis) + cols[:, None, :]).reshape(-1, 6)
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

    lat_axis, lon_axis = _load_axes()
    lat = np.repeat(lat_axis, len(lon_axis))
    lon = np.tile(lon_axis, len(lat_axis))
    return cKDTree(_unit_xyz(lat, lon))


def _nearest_k(lat, lon, k):
    """Select candidates by bounding radius, then rank them by WGS 84 distance."""
    tree = _index()
    xyz = _unit_xyz(lat, lon)

    chord = tree.query(xyz, k=[k])[0][:, 0]
    angle = 2 * np.arcsin(np.clip(chord / 2, 0, 1))

    # WGS 84 bounds for the same spherical angle give a safe candidate radius.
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

    lat_axis, lon_axis = _load_axes()
    size = len(lat_axis) * len(lon_axis)
    integer_k = isinstance(k, (int, np.integer)) and not isinstance(k, (bool, np.bool_))
    if not integer_k or not 1 <= k <= size:
        raise ValueError(f"k must be an integer from 1 to {size}.")

    if max_distance_km is not None and not (
        np.isfinite(max_distance_km) and max_distance_km >= 0
    ):
        raise ValueError("max_distance_km must be finite and nonnegative.")

    shape = lat.shape if k == 1 else (*lat.shape, k)
    lat, lon = lat.ravel(), lon.ravel()

    valid = np.flatnonzero(
        (lat_axis[0] <= lat) & (lat <= lat_axis[-1])
        & (lon_axis[0] <= lon) & (lon <= lon_axis[-1])
    )

    ids = np.full((len(lat), k), -1, dtype=np.int64)
    km = np.full((len(lat), k), np.nan)
    regional = (
        lat_axis[0] > -90
        and lat_axis[-1] < 90
        and lon_axis[-1] - lon_axis[0] < 180
    )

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