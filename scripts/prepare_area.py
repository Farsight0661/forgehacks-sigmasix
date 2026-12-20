"""Do everything for an area in one go: download elevation, download OSM,
build the terrain grid, make the placeholder heat map and the lawnmower
baseline mission.

    python scripts/prepare_area.py --area demo

Files you get, all in data/processed/<area>/:
    terrain.npz              shared terrain grid
    heatmap_placeholder.npz  shared heat map (stand-in until the ML model is ready)
    lawnmower.json           shared waypoint list (baseline sweep)
    lawnmower_drone1.plan    open in QGroundControl
    *.png                    pictures to check it looks right
"""
import argparse
import subprocess
import sys
from pathlib import Path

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
        run("download_elevation.py", dl)
        try:
            run("download_osm.py", dl)
            run("build_grid.py", common)
        except subprocess.CalledProcessError:
            print("\nWARNING: no OpenStreetMap data, so the grid has height and slope only")
            print("(no trails, roads or water). Fix the download and run this again later.\n")
            run("build_grid.py", common + ["--no-osm"])
        run("make_placeholder_heatmap.py", ["--area", args.area])
        run("plan_lawnmower.py", ["--area", args.area])
    except subprocess.CalledProcessError:
        raise SystemExit("\nA step failed; see the message above.")
    print("\nAll done.")


if __name__ == "__main__":
    main()
