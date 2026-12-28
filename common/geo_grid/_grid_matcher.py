from pyproj import Geod

import numpy as np

GEOD = Geod(ellps="WGS84")

class GridMatcher:
    """
    Immutable grid representation with an optional cKDTree index.
    """

    def __init__(self, latitudes, longitudes):
        self.lat_axis = np.array(latitudes, dtype=np.float64, copy=True)
        self.lon_axis = np.array(longitudes, dtype=np.float64, copy=True)

        if (
            (self.lat_axis.ndim != 1) or
            (self.lon_axis.ndim != 1) or 
            (self.lat_axis.size == 0) or 
            (self.lon_axis.size == 0) or 
            (not np.isfinite(self.lat_axis).all()) or 
            (not np.isfinite(self.lon_axis).all())
        ):
            raise ValueError("Invalid grid axes.")

        if (
            np.any(np.diff(self.lat_axis) <= 0) or 
            np.any(np.diff(self.lon_axis) <= 0)
        ):
            raise ValueError("Grid axes must be strictly increasing.")

        if (
            (self.lat_axis[0] < -90) or
            (self.lat_axis[-1] > 90) or
            (self.lon_axis[0] < -180) or
            (self.lon_axis[-1] > 180)
        ):
            raise ValueError("Grid coordinates outside EPSG:4326 bounds.")

        steps = np.concatenate((np.diff(self.lat_axis), np.diff(self.lon_axis)))

        if steps.size and not np.allclose(steps, steps[0], rtol=1e-9, atol=1e-12):
            raise ValueError("Expected equally spaced grid axes.")

        # The grid is immutable after construction.
        self.lat_axis.flags.writeable = False
        self.lon_axis.flags.writeable = False

        self._tree = None

        self._regional = (
            (self.lat_axis[0] > -90) and 
            (self.lat_axis[-1] < 90) and
            (self.lon_axis[-1] - self.lon_axis[0] < 180)
        )

    @property
    def grid_size(self):
        return len(self.lat_axis) * len(self.lon_axis)

    @property
    def uses_fast_single_point_search(self):
        return self._regional

    def prepare(self, k=1):
        """
        Prepare the index in advance when it is needed.

        For k=1 and a regional grid, the optimized six-node
        search is used instead of KD-Tree.
        """
        if k != 1 or (not self._regional):
            self.build_index()

        return self

    def build_index(self):
        """
        Build cKDTree only once for this GridMatcher instance.

        Calling this method repeatedly does not rebuild the index.
        """
        if (self._tree is None):
            from scipy.spatial import cKDTree # pyright: ignore[reportAttributeAccessIssue]

            lat = np.repeat(self.lat_axis, len(self.lon_axis))
            lon = np.tile(self.lon_axis, len(self.lat_axis))

            self._tree = cKDTree(self._unit_xyz(lat, lon))

        return self._tree

    @staticmethod
    def _position(values, axis):
        """Map degrees to fractional grid row/column."""
        if len(axis) == 1:
            return np.zeros_like(values)

        return (
            (values - axis[0])
            * ((len(axis) - 1) / (axis[-1] - axis[0]))
        )

    @staticmethod
    def _unit_xyz(lat, lon):
        """Convert geographic coordinates to unit-sphere XYZ."""
        lat = np.deg2rad(lat)
        lon = np.deg2rad(lon)

        return np.column_stack(
            (
                np.cos(lat) * np.cos(lon),
                np.cos(lat) * np.sin(lon),
                np.sin(lat),
            )
        )

    def _distance_m(self, lat, lon, nodes):
        """
        Calculate WGS84 distances in metres.

        Internal node 0 corresponds to CSV grid_id 1.
        """
        rows, cols = np.divmod(nodes, len(self.lon_axis))

        lat = np.broadcast_to(lat, nodes.shape)
        lon = np.broadcast_to(lon, nodes.shape)

        _, _, meters = GEOD.inv(
            lon.ravel(),
            lat.ravel(),
            self.lon_axis[cols].ravel(),
            self.lat_axis[rows].ravel(),
        )

        return np.asarray(meters).reshape(nodes.shape)

    def _nearest_one(self, lat, lon):
        """
        Optimized single-neighbor search.

        Checks six local grid nodes without building KD-Tree.
        """
        row = np.rint(
            self._position(lat, self.lat_axis)
        ).astype(int)

        rows = np.clip(
            row[:, None] + [-1, 0, 1],
            0,
            len(self.lat_axis) - 1,
        )

        left = np.floor(
            self._position(lon, self.lon_axis)
        ).astype(int)

        cols = np.clip(
            left[:, None] + [0, 1],
            0,
            len(self.lon_axis) - 1,
        )

        nodes = (
            rows[:, :, None] * len(self.lon_axis)
            + cols[:, None, :]
        ).reshape(-1, 6)

        meters = self._distance_m(
            lat[:, None],
            lon[:, None],
            nodes,
        )

        # Keep the first candidate on numerical ties.
        best = np.round(meters, 6).argmin(axis=1)
        batch = np.arange(len(lat))

        return nodes[batch, best] + 1, meters[batch, best]

    def _nearest_k(self, lat, lon, k):
        """
        Select candidates using KD-Tree and rank using WGS84 distance.
        """
        tree = self.build_index()
        xyz = self._unit_xyz(lat, lon)

        chord = tree.query(xyz, k=[k])[0][:, 0]
        angle = 2 * np.arcsin(
            np.clip(chord / 2, 0, 1)
        )

        max_angle = np.minimum(
            np.pi,
            angle * (GEOD.a / GEOD.b) ** 3,
        )

        radius = 2 * np.sin(max_angle / 2) + 1e-12

        candidates = tree.query_ball_point(xyz, radius)

        ids = np.empty((len(lat), k), dtype=np.int64)
        distances = np.empty((len(lat), k))

        for i, group in enumerate(candidates):
            nodes = np.asarray(group, dtype=np.int64)

            meters = self._distance_m(
                lat[i],
                lon[i],
                nodes,
            )

            order = np.lexsort(
                (nodes, np.round(meters, 6))
            )[:k]

            ids[i] = nodes[order] + 1
            distances[i] = meters[order]

        return ids, distances



    def k_nearest(
        self,
        latitude,
        longitude,
        k=1,
        *,
        return_distance=False,
        max_distance_km=None,
    ):
        """
        Find k nearest grid points by WGS84 geodesic distance.

        latitude, longitude: degrees, either two scalars or two 1-D arrays of
        equal length. Entry i in each array describes the same position.
        k: neighbours per position, ordered by distance then ID (ties to 1 µm).
        return_distance: return (grid_ids, distances_km) when True.
        max_distance_km: optional inclusive cutoff applied to each neighbour.

        Missing, outside or too-distant matches return ID -1
        and distance NaN.

        Scalar input:
            k=1 -> scalar ID
            k>1 -> array of k IDs

        Array input:
            k=1 -> (n,) IDs
            k>1 -> (n, k) IDs
        """
        lat = np.asarray(latitude, dtype=float)
        lon = np.asarray(longitude, dtype=float)

        if lat.shape != lon.shape or lat.ndim > 1:
            raise ValueError("Pass two scalars or two equal-length 1-D arrays.")

        integer_k = (
            isinstance(k, (int, np.integer)) and
            (not isinstance(k, (bool, np.bool_)))
        )

        if (not integer_k) or (not 1 <= k <= self.grid_size):
            raise ValueError(f"k must be an integer from 1 to {self.grid_size}.")

        k = int(k)

        if (max_distance_km is not None):
            if (
                (not np.isscalar(max_distance_km)) or
                (not np.isfinite(max_distance_km)) or
                (max_distance_km < 0) # pyright: ignore[reportOperatorIssue]
            ):
                raise ValueError("max_distance_km must be finite and nonnegative.")

        shape = lat.shape if k == 1 else (*lat.shape, k)

        lat = lat.ravel()
        lon = lon.ravel()

        valid = np.flatnonzero(
            np.isfinite(lat) &
            np.isfinite(lon) &
            (self.lat_axis[0] <= lat) &
            (lat <= self.lat_axis[-1]) &
            (self.lon_axis[0] <= lon) &
            (lon <= self.lon_axis[-1])
        )

        ids = np.full((len(lat), k), -1, dtype=np.int64)
        km = np.full((len(lat), k), np.nan)

        block_size = max(1, min(16384, 100000 // k))

        for start in range(0, len(valid), block_size):
            idx = valid[start:start + block_size]

            if k == 1 and self._regional:
                found, meters = self._nearest_one(
                    lat[idx], lon[idx]
                )
            else:
                found, meters = self._nearest_k(
                    lat[idx], lon[idx], k
                )

            ids[idx] = found.reshape(-1, k)
            km[idx] = meters.reshape(-1, k) / 1000

        if (max_distance_km is not None):
            too_far = km > max_distance_km
            ids[too_far] = -1
            km[too_far] = np.nan

        ids = ids.reshape(shape)
        km = km.reshape(shape)

        if shape == ():
            ids = ids.item()
            km = km.item()

        return (ids, km) if return_distance else ids