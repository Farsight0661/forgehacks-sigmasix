"""Step 1b: download OpenStreetMap trails, roads, water, buildings, forest.

    python scripts/download_osm.py --area demo
"""
import argparse

import _setup_path  # noqa: F401
from sarplanner.config import add_area_args, area_from_args
from sarplanner.data.osm import download_osm


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_area_args(p)
    p.add_argument("--force", action="store_true", help="download again even if the file exists")
    args = p.parse_args()
    area = area_from_args(args)
    out = area.raw_dir / "osm.json"
    if out.exists() and not args.force:
        print(f"Already have {out} (use --force to download again)")
        return
    print(f"Downloading OpenStreetMap features for '{area.name}' {area.bbox}")
    try:
        download_osm(area.bbox, out)
    except RuntimeError as err:
        raise SystemExit(f"\n{err}")


if __name__ == "__main__":
    main()
