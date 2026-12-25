"""Download the real terrain for every park the likelihood model uses.

    python scripts/prepare_parks.py            # all parks in config/areas.yaml
    python scripts/prepare_parks.py --area demo

For each park this saves two grids in data/processed/<park>/:
    terrain_wide.npz   about 16 km across, where simulated people walk
    terrain.npz        the middle 8 km, the area the drone searches

People often leave the search area. Simulating them on the wide grid lets us
count that honestly instead of trapping them at the edge.
"""
import argparse

import _setup_path  # noqa: F401
from sarplanner.config import area_names, load_area, widen_bbox
from sarplanner.data.build_grid import build_terrain_grid, grid_frame
from sarplanner.data.elevation import download_elevation
from sarplanner.data.overture import download_overture, load_overture_features
from sarplanner.data.worldcover import use_satellite_forest
from sarplanner.formats import save_grid
from sarplanner.viz import preview_terrain

MARGIN_M = 4000


def prepare(name: str, force: bool = False) -> None:
    area = load_area(name)
    wide_box = widen_bbox(area.bbox, MARGIN_M)
    dem = area.raw_dir / "elevation_wide.tif"
    feats = area.raw_dir / "overture_wide.json"
    if force or not dem.exists():
        download_elevation(wide_box, dem)
    if force or not feats.exists():
        download_overture(wide_box, feats)
    wide = build_terrain_grid(wide_box, area.cell_size_m, dem, load_overture_features(feats), name)
    use_satellite_forest(wide)
    _, ox, oy, rows, cols = grid_frame(area.bbox, area.cell_size_m)
    row0 = round((wide.origin_y - oy) / wide.cell_size_m)
    col0 = round((ox - wide.origin_x) / wide.cell_size_m)
    search = wide.crop(row0, col0, rows, cols)
    search.bbox_lonlat = list(area.bbox)
    save_grid(wide, area.processed_dir / "terrain_wide.npz")
    save_grid(search, area.processed_dir / "terrain.npz")
    preview_terrain(search, area.processed_dir / "terrain.png")
    print(f"{name}: done")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--area", action="append", help="only this park (can be given more than once)")
    p.add_argument("--force", action="store_true", help="download again even if files exist")
    args = p.parse_args()
    names = args.area or [n for r in ("train", "validation", "test") for n in area_names(r)]
    for name in names:
        prepare(name, args.force)


if __name__ == "__main__":
    main()
