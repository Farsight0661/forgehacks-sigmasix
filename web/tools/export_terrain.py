"""Make web/data/terrain.json, the map the TRACE web page draws.

Run from the repo root:   python web/tools/export_terrain.py
Needs one extra package:  pip install pyarrow

Elevation comes from USGS 3DEP. Trails, roads and lakes come from Overture Maps,
which republishes OpenStreetMap data as files anyone can download.
"""

from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path

import numpy as np
from affine import Affine
from pyproj import Transformer
from shapely import from_wkb, transform
from shapely.geometry import box

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sarplanner.data.build_grid import grid_frame, resample_elevation  # noqa: E402
from sarplanner.data.elevation import download_elevation  # noqa: E402

BBOX = (-105.697, 40.275, -105.600, 40.349)  # west, south, east, north
CELL_M = 20.0
LAST_SEEN = (-105.6455, 40.3120)
HOME = (-105.6440, 40.3105)
OVERTURE = "overturemaps-us-west-2/release/2026-12-16.0/"


def overture(kind: str):
    """Every feature of one kind that touches the box: (class, name, shape)."""
    import pyarrow.compute as pc
    import pyarrow.dataset as ds
    import pyarrow.fs as fs

    s3 = fs.S3FileSystem(anonymous=True, region="us-west-2", proxy_options=os.environ.get("HTTPS_PROXY"))
    west, south, east, north = BBOX
    b = lambda side: pc.field("bbox", side)  # noqa: E731
    table = ds.dataset(OVERTURE + kind, filesystem=s3, format="parquet").to_table(
        columns={"cls": pc.field("class"), "name": pc.field("names", "primary"), "g": pc.field("geometry")},
        filter=(b("xmin") < east) & (b("xmax") > west) & (b("ymin") < north) & (b("ymax") > south),
    )
    return [(r["cls"], r["name"], from_wkb(r["g"])) for r in table.to_pylist()]


def main() -> None:
    dem = ROOT / "data/raw/web/elevation.tif"
    if not dem.exists():
        dem.parent.mkdir(parents=True, exist_ok=True)
        download_elevation(BBOX, dem)
    crs, ox, oy, rows, cols = grid_frame(BBOX, CELL_M)
    elev = resample_elevation(dem, crs, Affine(CELL_M, 0, ox, 0, -CELL_M, oy), (rows, cols))
    width, height = cols * CELL_M, rows * CELL_M

    fwd = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    inv = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    frame = box(0, 0, width, height)

    def local(shape, simplify_m):
        """Lon/lat to metres east and south of the north-west corner, cut to the map."""

        def move(c):
            x, y = fwd.transform(c[:, 0], c[:, 1])
            return np.column_stack([x - ox, oy - y])

        return transform(shape, move).intersection(frame).simplify(simplify_m)

    def parts(shape, wanted):
        found = [g for g in getattr(shape, "geoms", [shape]) if g.geom_type == wanted]
        return [[[round(x), round(y)] for x, y in (g.exterior if wanted == "Polygon" else g).coords] for g in found]

    trails, roads, streams, lakes = [], [], [], []
    for cls, name, g in overture("theme=transportation/type=segment"):
        lines = parts(local(g, 6), "LineString")
        (trails if cls in ("path", "footway", "track", "steps") else roads).extend(lines)
    for cls, name, g in overture("theme=base/type=water"):
        shape = local(g, 4)
        if g.geom_type.endswith("Polygon"):
            for ring in parts(shape, "Polygon"):
                lakes.append({"name": name, "ring": ring})
        elif g.geom_type.endswith("LineString"):
            streams.extend(parts(shape, "LineString"))

    def corner(x, y):
        lon, lat = inv.transform(ox + x, oy - y)
        return [round(lon, 6), round(lat, 6)]

    def point(lonlat):
        x, y = fwd.transform(*lonlat)
        return [round(x - ox, 1), round(oy - y, 1)]

    out = {
        "format": "trace-terrain",
        "version": 1,
        "area_name": "Bear Lake, Rocky Mountain National Park",
        "rows": rows,
        "cols": cols,
        "cell_size_m": CELL_M,
        "corners": {"nw": corner(0, 0), "ne": corner(width, 0), "sw": corner(0, height), "se": corner(width, height)},
        "last_seen": point(LAST_SEEN),
        "home": point(HOME),
        "elevation_dm_b64": base64.b64encode(np.round(elev * 10).astype("<u2").tobytes()).decode(),
        "trails": trails,
        "roads": roads,
        "streams": streams,
        "lakes": lakes,
        "credit": "Elevation: USGS 3DEP. Trails and water: OpenStreetMap contributors, Overture Maps Foundation.",
    }
    path = ROOT / "web/data/terrain.json"
    path.write_text(json.dumps(out, separators=(",", ":")))
    print(f"{path}: {rows} x {cols}, {elev.min():.0f} to {elev.max():.0f} m, {path.stat().st_size / 1e3:.0f} kB, "
          f"{len(trails)} trails, {len(lakes)} lakes")


if __name__ == "__main__":
    main()
