"""Download USGS 3DEP elevation for a bounding box.

USGS publishes the 3DEP "seamless" elevation model as 1 degree x 1 degree
GeoTIFF tiles on Amazon S3. The files are cloud-optimised, which means we can
read just the small window we need over the internet instead of downloading a
whole tile (each tile is hundreds of MB).

Datasets:

* ``13``: 1/3 arc-second, about 10 m between samples. Covers the lower 48 states.
* ``1``: 1 arc-second, about 30 m. Covers the lower 48, Hawaii and most of Alaska.

Elevations are metres above mean sea level (NAVD88).
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

S3_BASE = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation"


def tile_name(lat_top: int, lon_left: int) -> str:
    """USGS tile name, for example n41w106 for the tile whose top edge is 41N
    and whose left (west) edge is 106W."""
    ns = "n" if lat_top >= 0 else "s"
    ew = "w" if lon_left < 0 else "e"
    return f"{ns}{abs(lat_top):02d}{ew}{abs(lon_left):03d}"


def tiles_for_bbox(bbox) -> list[str]:
    """Names of every 1 degree tile the bounding box touches."""
    w, s, e, n = bbox
    names = []
    for lat_top in range(math.floor(s) + 1, math.ceil(n) + 1):
        for lon_left in range(math.floor(w), math.ceil(e)):
            names.append(tile_name(lat_top, lon_left))
    return names


def tile_url(name: str, dataset: str = "13") -> str:
    return f"{S3_BASE}/{dataset}/TIFF/current/{name}/USGS_{dataset}_{name}.tif"


def download_elevation(bbox, out_path: str | Path, dataset: str = "13", margin_deg: float = 0.005) -> Path:
    """Save the elevation inside ``bbox`` (plus a small margin) as a GeoTIFF.

    The result stays in the source's lat/lon coordinates. ``build_grid`` later
    resamples it onto the metre-based grid.
    """
    import rasterio
    from rasterio.merge import merge

    w, s, e, n = bbox
    bounds = (w - margin_deg, s - margin_deg, e + margin_deg, n + margin_deg)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # GDAL settings that make reading over HTTP quick and quiet. The CA bundle
    # line fixes "SSL certificate problem" errors some Windows setups hit.
    import os

    import certifi

    env = rasterio.Env(
        CURL_CA_BUNDLE=os.environ.get("CURL_CA_BUNDLE", certifi.where()),
        GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
        CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
        GDAL_HTTP_MAX_RETRY="3",
        GDAL_HTTP_RETRY_DELAY="2",
    )
    with env:
        sources = []
        try:
            for name in tiles_for_bbox(bounds):
                url = tile_url(name, dataset)
                print(f"  reading tile {name} from USGS ...")
                try:
                    sources.append(rasterio.open("/vsicurl/" + url))
                except rasterio.errors.RasterioIOError as err:
                    raise RuntimeError(
                        f"Could not open USGS tile {name} ({url}).\n"
                        "Check your internet connection. If the area is outside "
                        "the lower 48 states, try --dataset 1."
                    ) from err
            nodata = sources[0].nodata
            mosaic, transform = merge(sources, bounds=bounds, nodata=nodata)
            profile = sources[0].profile.copy()
        finally:
            for src in sources:
                src.close()

    data = mosaic[0].astype("float32")
    if nodata is not None:
        data[data == nodata] = np.nan
    if np.isnan(data).all():
        raise RuntimeError("USGS returned no elevation for this area.")

    profile.update(
        driver="GTiff",
        height=data.shape[0],
        width=data.shape[1],
        count=1,
        dtype="float32",
        transform=transform,
        nodata=np.nan,
        compress="deflate",
        tiled=False,
    )
    for key in ("blockxsize", "blockysize", "interleave", "photometric"):
        profile.pop(key, None)
    with rasterio.open(out_path, "w", **profile) as dst:
        dst.write(data, 1)
    print(
        f"  saved {out_path}  ({data.shape[1]} x {data.shape[0]} samples, "
        f"{np.nanmin(data):.0f} to {np.nanmax(data):.0f} m)"
    )
    return out_path
