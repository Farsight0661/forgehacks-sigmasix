"""Score a plan: how much of the heat map's probability does the camera see?"""

from __future__ import annotations

import numpy as np

from ..formats.grid import Grid
from ..formats.waypoints import DroneRoute


def seen_mask(grid: Grid, routes: list[DroneRoute], swath_m: float) -> np.ndarray:
    """1 for every cell within swath/2 of any route's path."""
    from pyproj import Transformer
    from rasterio.features import rasterize
    from shapely.geometry import LineString, Point

    t = Transformer.from_crs("EPSG:4326", grid.crs, always_xy=True)
    shapes = []
    for r in routes:
        xy = [t.transform(w.lon, w.lat) for w in r.waypoints]
        geom = LineString(xy) if len(xy) > 1 else Point(xy[0])
        shapes.append(geom.buffer(swath_m / 2))
    return rasterize(
        ((g, 1) for g in shapes),
        out_shape=grid.shape,
        transform=grid.rasterio_transform(),
        fill=0,
        dtype="uint8",
    )


def probability_covered(heatmap: Grid, routes: list[DroneRoute], swath_m: float) -> float:
    mask = seen_mask(heatmap, routes, swath_m)
    return float(heatmap["probability"][mask == 1].sum())
