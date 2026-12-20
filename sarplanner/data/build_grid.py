"""Combine elevation and OpenStreetMap data into one terrain grid file.

Steps:

1. Pick a flat, metre-based projection for the area (the local UTM zone).
2. Lay a grid of square cells over the bounding box.
3. Resample the elevation onto the grid and work out slope.
4. Burn OSM features into yes/no masks (is there a trail in this cell?).
5. Work out how far every cell is from the nearest trail, road and water.
6. Save it all as one grid file (see docs/FILE_FORMATS.md).
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from ..formats.grid import KIND_TERRAIN, Grid

# Distances are capped here so "no trail in the whole area" is still a number.
MAX_DISTANCE_M = 5000.0

LAYER_INFO = {
    "elevation_m": {"units": "m", "description": "Ground height above mean sea level (USGS 3DEP)"},
    "slope_deg": {"units": "degrees", "description": "Steepness of the ground, 0 = flat"},
    "trail": {"units": "0/1", "description": "1 where an OSM trail or path crosses the cell"},
    "road": {"units": "0/1", "description": "1 where an OSM road crosses the cell"},
    "water": {"units": "0/1", "description": "1 where there is a river, stream or lake"},
    "building": {"units": "0/1", "description": "1 where there is a building"},
    "forest": {"units": "0/1", "description": "1 where OSM marks woods or forest"},
    "dist_trail_m": {"units": "m", "description": f"Distance to nearest trail (capped at {MAX_DISTANCE_M:.0f})"},
    "dist_road_m": {"units": "m", "description": f"Distance to nearest road (capped at {MAX_DISTANCE_M:.0f})"},
    "dist_water_m": {"units": "m", "description": f"Distance to nearest water (capped at {MAX_DISTANCE_M:.0f})"},
}


def utm_crs_for(lon: float, lat: float) -> str:
    """EPSG code of the UTM zone containing (lon, lat)."""
    zone = int(math.floor((lon + 180) / 6)) + 1
    return f"EPSG:{(32600 if lat >= 0 else 32700) + zone}"


def grid_frame(bbox, cell_size_m: float):
    """Where the grid sits: (crs, origin_x, origin_y, rows, cols).

    The grid is the smallest whole number of cells that covers the bbox.
    """
    from pyproj import Transformer

    w, s, e, n = bbox
    crs = utm_crs_for((w + e) / 2, (s + n) / 2)
    t = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    # Sample along the edges because a lat/lon box is slightly curved in UTM.
    lons = np.concatenate([np.linspace(w, e, 50), np.full(50, e), np.linspace(e, w, 50), np.full(50, w)])
    lats = np.concatenate([np.full(50, s), np.linspace(s, n, 50), np.full(50, n), np.linspace(n, s, 50)])
    xs, ys = t.transform(lons, lats)
    min_x = math.floor(min(xs) / cell_size_m) * cell_size_m
    max_y = math.ceil(max(ys) / cell_size_m) * cell_size_m
    cols = int(math.ceil((max(xs) - min_x) / cell_size_m))
    rows = int(math.ceil((max_y - min(ys)) / cell_size_m))
    return crs, float(min_x), float(max_y), rows, cols


def resample_elevation(dem_path: str | Path, crs, transform, shape) -> np.ndarray:
    """Resample the downloaded elevation GeoTIFF onto our grid."""
    import rasterio
    from rasterio.warp import Resampling, reproject

    out = np.full(shape, np.nan, dtype="float32")
    with rasterio.open(dem_path) as src:
        reproject(
            source=rasterio.band(src, 1),
            destination=out,
            src_nodata=src.nodata,
            dst_transform=transform,
            dst_crs=crs,
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )
    if np.isnan(out).any():
        # Fill small gaps (edges, missing samples) with the nearest good value.
        from scipy import ndimage

        missing = np.isnan(out)
        if missing.all():
            raise RuntimeError("No elevation overlaps the grid. Is the bbox right?")
        idx = ndimage.distance_transform_edt(missing, return_distances=False, return_indices=True)
        out = out[tuple(idx)]
    return out


def slope_degrees(elev: np.ndarray, cell_size_m: float) -> np.ndarray:
    dz_dy, dz_dx = np.gradient(elev.astype("float64"), cell_size_m)
    return np.degrees(np.arctan(np.hypot(dz_dx, dz_dy))).astype("float32")


def rasterize_category(shapes_lonlat, crs, transform, shape) -> np.ndarray:
    """1 in every cell a shape touches, 0 elsewhere."""
    from pyproj import Transformer
    from rasterio.features import rasterize
    from shapely import transform as shp_transform

    if not shapes_lonlat:
        return np.zeros(shape, dtype="uint8")
    t = Transformer.from_crs("EPSG:4326", crs, always_xy=True)

    def to_xy(coords):
        x, y = t.transform(coords[:, 0], coords[:, 1])
        return np.column_stack([x, y])

    projected = [shp_transform(g, to_xy) for g in shapes_lonlat]
    return rasterize(
        ((g, 1) for g in projected if not g.is_empty),
        out_shape=shape,
        transform=transform,
        fill=0,
        all_touched=True,
        dtype="uint8",
    )


def distance_to(mask: np.ndarray, cell_size_m: float) -> np.ndarray:
    """Metres from each cell to the nearest cell where mask is 1."""
    from scipy import ndimage

    if not mask.any():
        return np.full(mask.shape, MAX_DISTANCE_M, dtype="float32")
    d = ndimage.distance_transform_edt(mask == 0) * cell_size_m
    return np.minimum(d, MAX_DISTANCE_M).astype("float32")


def build_terrain_grid(
    bbox,
    cell_size_m: float,
    dem_path: str | Path,
    osm_features: dict[str, list] | None,
    area_name: str = "",
) -> Grid:
    """Build the terrain grid. ``osm_features`` comes from ``osm.parse_osm``;
    pass None to build an elevation-only grid."""
    from affine import Affine

    crs, ox, oy, rows, cols = grid_frame(bbox, cell_size_m)
    transform = Affine(cell_size_m, 0, ox, 0, -cell_size_m, oy)
    shape = (rows, cols)
    print(f"  grid: {cols} x {rows} cells of {cell_size_m:g} m in {crs}")

    elev = resample_elevation(dem_path, crs, transform, shape)
    layers: dict[str, np.ndarray] = {
        "elevation_m": elev,
        "slope_deg": slope_degrees(elev, cell_size_m),
    }

    feats = osm_features or {}
    for cat in ("trail", "road", "water", "building", "forest"):
        layers[cat] = rasterize_category(feats.get(cat, []), crs, transform, shape)
    for cat in ("trail", "road", "water"):
        layers[f"dist_{cat}_m"] = distance_to(layers[cat], cell_size_m)

    counts = ", ".join(f"{c} {int(layers[c].sum())}" for c in ("trail", "road", "water", "building", "forest"))
    print(f"  cells marked: {counts}")

    return Grid(
        layers=layers,
        crs=crs,
        origin_x=ox,
        origin_y=oy,
        cell_size_m=cell_size_m,
        kind=KIND_TERRAIN,
        area_name=area_name,
        bbox_lonlat=list(bbox),
        layer_info={k: LAYER_INFO[k] for k in layers},
        extra={
            "sources": {
                "elevation": "USGS 3DEP (public domain)",
                "features": "OpenStreetMap contributors (ODbL)" if osm_features is not None else "none",
            }
        },
    )
