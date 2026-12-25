"""Where the trees are, from a satellite map: ESA WorldCover 2021 (v200).

OpenStreetMap misses most of the forest in some parks (in the North Cascades it had
8% of the area as forest, the satellite map 59%), so we use this instead.
Each 10 m dot has one land type; 10 means tree cover. A map cell counts as forest
when more than half of it is tree cover.

(c) ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021)
processed by ESA WorldCover consortium. Licence: CC BY 4.0.
"""

from __future__ import annotations

import math

import numpy as np

from ..formats.grid import Grid

URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{}_Map.tif"
TREES = 10
SOURCE = "ESA WorldCover 2021 v200 (CC BY 4.0)"


def tiles(west: float, south: float, east: float, north: float) -> list[str]:
    """Names of the 3 x 3 degree tiles that cover a box. Each is named after its
    south-west corner."""
    out = []
    for la in range(math.floor(south / 3) * 3, math.floor(north / 3) * 3 + 1, 3):
        for lo in range(math.floor(west / 3) * 3, math.floor(east / 3) * 3 + 1, 3):
            out.append(f"{'N' if la >= 0 else 'S'}{abs(la):02d}{'E' if lo >= 0 else 'W'}{abs(lo):03d}")
    return out


def tree_share(grid: Grid) -> np.ndarray:
    """Share of each map cell under tree cover, 0 to 1."""
    import rasterio
    from pyproj import Transformer
    from rasterio.warp import Resampling, reproject
    from rasterio.windows import from_bounds

    r = np.array([0, 0, grid.rows, grid.rows]) - 0.5
    c = np.array([0, grid.cols, 0, grid.cols]) - 0.5
    x, y = grid.cell_center_xy(r, c)
    lon, lat = Transformer.from_crs(grid.crs, "EPSG:4326", always_xy=True).transform(x, y)
    pad = 0.005
    box = lon.min() - pad, lat.min() - pad, lon.max() + pad, lat.max() + pad
    total = np.zeros(grid.shape, dtype="float32")
    for tile in tiles(*box):
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"), rasterio.open(URL.format(tile)) as src:
            b = src.bounds
            part = max(box[0], b.left), max(box[1], b.bottom), min(box[2], b.right), min(box[3], b.top)
            window = from_bounds(*part, src.transform).round_offsets().round_lengths()
            trees = (src.read(1, window=window) == TREES).astype("float32")
            out = np.zeros(grid.shape, dtype="float32")
            reproject(
                trees, out, src_transform=src.window_transform(window), src_crs=src.crs,
                dst_transform=grid.rasterio_transform(), dst_crs=grid.crs, resampling=Resampling.average,
            )
            total += np.nan_to_num(out)
    return total


def use_satellite_forest(grid: Grid) -> Grid:
    """Swap the grid's forest layer for the satellite one. Changes nothing else."""
    grid.layers["forest"] = (tree_share(grid) > 0.5).astype("uint8")
    grid.layer_info["forest"] = {"units": "0/1", "description": "1 where more than half of the cell is tree cover (ESA WorldCover 2021)"}
    grid.extra = {**grid.extra, "sources": {**grid.extra.get("sources", {}), "forest": SOURCE}}
    return grid
