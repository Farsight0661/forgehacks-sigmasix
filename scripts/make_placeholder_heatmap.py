"""Make a stand-in heat map from simple rules (until the ML model is ready).

    python scripts/make_placeholder_heatmap.py --area demo
"""
import argparse

import _setup_path  # noqa: F401
from sarplanner.config import load_area
from sarplanner.formats import load_grid, save_grid
from sarplanner.heatmap.placeholder import placeholder_heatmap
from sarplanner.viz import preview_heatmap


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--area", default="demo")
    args = p.parse_args()
    area = load_area(args.area)
    if not area.last_known_point:
        raise SystemExit(f"Add last_known_point for '{area.name}' in config/areas.yaml")
    terrain = load_grid(area.processed_dir / "terrain.npz")
    hm = placeholder_heatmap(terrain, area.last_known_point)
    out = area.processed_dir
    print(f"  saved {save_grid(hm, out / 'heatmap_placeholder.npz')}")
    print(f"  saved {preview_heatmap(terrain, hm, out / 'heatmap_placeholder.png', lkp=area.last_known_point)}")


if __name__ == "__main__":
    main()
