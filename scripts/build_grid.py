"""Step 2: combine the downloaded elevation and OSM data into terrain.npz.

    python scripts/build_grid.py --area demo
    python scripts/build_grid.py --area demo --cell-size 10

Writes data/processed/<area>/terrain.npz (the shared grid file), plus
terrain.tif (open in QGIS) and terrain_preview.png (a quick look).
"""
import argparse

import _setup_path  # noqa: F401
from sarplanner.config import add_area_args, area_from_args
from sarplanner.data.build_grid import build_terrain_grid
from sarplanner.data.osm import load_osm_features
from sarplanner.formats import save_geotiff, save_grid
from sarplanner.viz import preview_terrain


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_area_args(p)
    p.add_argument("--no-osm", action="store_true", help="build from elevation only")
    args = p.parse_args()
    area = area_from_args(args)

    dem = area.raw_dir / "elevation.tif"
    osm = area.raw_dir / "osm.json"
    if not dem.exists():
        raise SystemExit(f"Missing {dem}. Run scripts/download_elevation.py first.")
    feats = None
    if not args.no_osm:
        if not osm.exists():
            raise SystemExit(f"Missing {osm}. Run scripts/download_osm.py first (or pass --no-osm).")
        feats = load_osm_features(osm)

    print(f"Building terrain grid for '{area.name}'")
    grid = build_terrain_grid(area.bbox, area.cell_size_m, dem, feats, area_name=area.name)
    out = area.processed_dir
    print(f"  saved {save_grid(grid, out / 'terrain.npz')}")
    print(f"  saved {save_geotiff(grid, out / 'terrain.tif')}")
    print(f"  saved {preview_terrain(grid, out / 'terrain_preview.png')}")


if __name__ == "__main__":
    main()
