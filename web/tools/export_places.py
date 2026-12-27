"""Save the ready-made parks for the web page: a map and one trained-model plan each.

    python web/tools/export_places.py                  # every park but Bear Lake
    python web/tools/export_places.py --area yosemite

Writes web/data/places/<park>.json and <park>_plan.json, then the list in index.json.
Bear Lake keeps its own files (export_terrain.py and export_plans.py).
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from sarplanner.config import load_area  # noqa: E402
from sarplanner.places import download_features, download_heights, start_points, web_terrain  # noqa: E402
from sarplanner.service import PlanService  # noqa: E402

OUT = ROOT / "web/data/places"
TITLES = {
    "smokies": ("Mount Le Conte", "Great Smoky Mountains National Park, Tennessee"),
    "cascades": ("Rainy Pass", "North Cascades, Washington"),
    "lassen": ("Lassen Peak", "Lassen Volcanic National Park, California"),
    "teton": ("Jenny Lake", "Grand Teton National Park, Wyoming"),
    "rainier": ("Paradise", "Mount Rainier National Park, Washington"),
    "glacier": ("Many Glacier", "Glacier National Park, Montana"),
    "olympic": ("Sol Duc", "Olympic National Park, Washington"),
    "shenandoah": ("Old Rag", "Shenandoah National Park, Virginia"),
    "whites": ("Franconia Notch", "White Mountains, New Hampshire"),
    "yosemite": ("Yosemite Valley", "Yosemite National Park, California"),
}


def export(name: str, service: PlanService) -> None:
    area = load_area(name)
    grid, _ = service.area(name)
    with tempfile.TemporaryDirectory() as tmp:
        dem = Path(tmp) / "elevation.tif"
        credit = download_heights(area.bbox, dem)
        features = download_features(area.bbox, ("transportation/type=segment", "base/type=water"))
        page = web_terrain(name, ", ".join(TITLES[name]), area.bbox, dem, features, grid, credit)
    (OUT / f"{name}.json").write_text(json.dumps(page, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    seen, home = (dict(zip(("lon", "lat"), map(float, grid.cell_center_lonlat(*c)))) for c in start_points(grid))
    reply = service.plan({"area": name, "last_seen": seen, "home": home, "subject": "hiker", "hours_missing": 3, "drones": 1, "battery_min": 25})
    del reply["updates"]
    heat = reply["heatmap"]
    heat["values"] = [float(f"{v:.2e}") if v > 1e-8 else 0 for v in heat["values"]]
    (OUT / f"{name}_plan.json").write_text(json.dumps(reply, separators=(",", ":")))
    print(f"{name}: {len(page['trails'])} trails, {len(page['lakes'])} lakes, chance {reply['smart']['found_by_minute'][-1]:.0%}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--area", action="append", choices=TITLES, help="only this park (can be given more than once)")
    args = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    service = PlanService()
    for name in args.area or TITLES:
        export(name, service)
    index = []
    for name, (title, where) in TITLES.items():
        plan = OUT / f"{name}_plan.json"
        if not plan.exists():
            continue
        area, q = load_area(name), json.loads(plan.read_text())["request"]
        w, s, e, n = area.bbox
        index.append({"id": name, "name": title, "where": where, "role": area.role, "lat": round((s + n) / 2, 4), "lon": round((w + e) / 2, 4), "request": q})
    (OUT / "index.json").write_text(json.dumps(index, indent=1) + "\n")


if __name__ == "__main__":
    main()
