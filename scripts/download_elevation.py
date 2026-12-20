"""Step 1a: download USGS elevation for an area.

    python scripts/download_elevation.py --area demo
    python scripts/download_elevation.py --bbox -105.70 40.28 -105.62 40.34 --name mytest
"""
import argparse

import _setup_path  # noqa: F401
from sarplanner.config import add_area_args, area_from_args
from sarplanner.data.elevation import download_elevation


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_area_args(p)
    p.add_argument("--dataset", default="13", choices=["13", "1"], help="13 = ~10 m (default), 1 = ~30 m")
    p.add_argument("--force", action="store_true", help="download again even if the file exists")
    args = p.parse_args()
    area = area_from_args(args)
    out = area.raw_dir / "elevation.tif"
    if out.exists() and not args.force:
        print(f"Already have {out} (use --force to download again)")
        return
    print(f"Downloading elevation for '{area.name}' {area.bbox}")
    download_elevation(area.bbox, out, dataset=args.dataset)


if __name__ == "__main__":
    main()
