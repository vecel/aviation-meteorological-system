"""Match positions to the grid CSV using geodesic distance on WGS 84."""

from functools import lru_cache

from ._grid_matcher import GridMatcher
from ._load_grid_axes import load_grid_axes

GRID_URL = "http://namenode:9870/webhdfs/v1/reference/geo_grid/v1/grid_points.csv?op=OPEN"

@lru_cache(maxsize=1)
def _default_matcher():
    return GridMatcher(*load_grid_axes(grid_url=GRID_URL))


def nearest_grid_points(
    latitude,
    longitude,
    k=1,
    *,
    return_distance=False,
    max_distance_km=None,
):
    """Backward-compatible wrapper."""
    return _default_matcher().k_nearest(
        latitude,
        longitude,
        k=k,
        return_distance=return_distance,
        max_distance_km=max_distance_km,
    )