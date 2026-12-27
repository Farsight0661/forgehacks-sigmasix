"""Do everything for an area in one go: download the terrain and map data,
build the terrain grid, and plan a search with the trained model.

    python scripts/prepare_area.py --area demo

Files you get, all in data/processed/<area>/:
    terrain.npz                       shared terrain grid
    heatmap_model.npz                 heat map from the trained model
    likelihood.json, lawnmower.json   shared waypoint lists
    likelihood_drone1_battery1.plan   open in QGroundControl
    *.png                             pictures to check it looks right

Map data comes from Overture Maps (the same OpenStreetMap data, on a faster
server). If that fails it falls back to OpenStreetMap's own Overpass servers.
"""
import argparse
import subprocess
import sys
from pathlib import Path

import _setup_path  # noqa: F401
from sarplanner.config import load_area

HERE = Path(__file__).resolve().parent


def run(script, extra):
    cmd = [sys.executable, str(HERE / script), *extra]
    print(f"\n=== {script} ===")
    subprocess.run(cmd, check=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--area", default="demo")
    p.add_argument("--cell-size", type=float)
    p.add_argument("--force", action="store_true", help="download again even if files exist")
    args = p.parse_args()
    common = ["--area", args.area] + (["--cell-size", str(args.cell_size)] if args.cell_size else [])
    dl = ["--area", args.area] + (["--force"] if args.force else [])
    try:
        try:
            if args.cell_size:
                raise subprocess.CalledProcessError(0, "skip")  # parks are always 30 m
            run("prepare_parks.py", dl)
        except subprocess.CalledProcessError:
            print("\nTrying the OpenStreetMap servers instead ...")
            run("download_elevation.py", dl)
            try:
                run("download_osm.py", dl)
                run("build_grid.py", common)
            except subprocess.CalledProcessError:
                print("\nWARNING: no trails, roads or water, so the grid has height and slope only.")
                print("Fix the download and run this again later.\n")
                run("build_grid.py", common + ["--no-osm"])
        if load_area(args.area).last_known_point:
            run("make_placeholder_heatmap.py", ["--area", args.area])
            lon, lat = load_area(args.area).last_known_point
            run("plan_search.py", ["--area", args.area, "--last-seen", str(lat), str(lon), "--no-web"])
    except subprocess.CalledProcessError:
        raise SystemExit("\nA step failed; see the message above.")
    print("\nAll done.")


if __name__ == "__main__":
    main()
