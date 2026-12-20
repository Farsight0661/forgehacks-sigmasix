"""A simple, hand-tuned heat map. NOT the real model; a stand-in so other
parts can be built and tested now.

Rough rules taken from lost-person behaviour research:
* people are usually found within a few km of where they were last seen,
* they tend to stay near trails and roads,
* they avoid very steep ground and do not stand in lakes.
"""

from __future__ import annotations

import numpy as np

from ..formats.grid import KIND_HEATMAP, Grid


def placeholder_heatmap(terrain: Grid, last_known_lonlat, typical_distance_m: float = 1500.0) -> Grid:
    rows, cols = np.indices(terrain.shape)
    x, y = terrain.cell_center_xy(rows, cols)

    from pyproj import Transformer

    t = Transformer.from_crs("EPSG:4326", terrain.crs, always_xy=True)
    lkp_x, lkp_y = t.transform(*last_known_lonlat)
    dist_lkp = np.hypot(x - lkp_x, y - lkp_y)

    score = np.exp(-dist_lkp / typical_distance_m)                   # near last known point
    score *= 1.0 + 2.0 * np.exp(-terrain["dist_trail_m"] / 150.0)    # near trails
    score *= 1.0 + 1.0 * np.exp(-terrain["dist_road_m"] / 150.0)     # near roads
    score *= np.exp(-terrain["slope_deg"] / 20.0)                     # flatter ground
    score *= np.where(terrain["water"] == 1, 0.1, 1.0)               # not in water

    p = (score / score.sum()).astype("float32")
    return terrain.new_like(
        {"probability": p},
        kind=KIND_HEATMAP,
        layer_info={"probability": {"units": "fraction", "description": "Chance the person is in this cell (sums to 1)"}},
    )
