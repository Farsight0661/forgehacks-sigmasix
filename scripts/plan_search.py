"""Plan a search with the trained model and save everything.

    python scripts/plan_search.py                                  # the demo case
    python scripts/plan_search.py --subject child --hours 6
    python scripts/plan_search.py --last-seen 40.312 -105.6455 --drones 2

Saves in data/processed/<area>/:
    likelihood.json, lawnmower.json   waypoint lists
    likelihood_drone1_battery1.plan   one file per battery, for QGroundControl
    likelihood.png                    a picture of the plan
and web/data/plan.json, which the web page shows when no server is running.
"""
import argparse
import json

import _setup_path  # noqa: F401
import numpy as np

from sarplanner.config import REPO_ROOT, load_area
from sarplanner.formats import KIND_HEATMAP, Mission, save_grid, save_mission
from sarplanner.mission.export import export_mission
from sarplanner.service import BadRequest, PlanService, demo_request
from sarplanner.viz import preview_mission


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--area", default="demo")
    p.add_argument("--last-seen", nargs=2, type=float, metavar=("LAT", "LON"))
    p.add_argument("--home", nargs=2, type=float, metavar=("LAT", "LON"))
    p.add_argument("--subject", default="hiker")
    p.add_argument("--hours", type=float, default=3)
    p.add_argument("--drones", type=int, default=1)
    p.add_argument("--battery", type=float, default=25)
    p.add_argument("--no-web", action="store_true", help="don't replace web/data/plan.json")
    args = p.parse_args()
    req = demo_request() if args.area == "demo" else {"area": args.area}
    req.update(subject=args.subject, hours_missing=args.hours, drones=args.drones, battery_min=args.battery)
    if args.last_seen:
        req["last_seen"] = dict(zip(("lat", "lon"), args.last_seen))
        req.pop("home", None)
    if args.home:
        req["home"] = dict(zip(("lat", "lon"), args.home))
    service = PlanService()
    try:
        out = service.plan(req)
    except BadRequest as err:
        raise SystemExit(f"Can't plan this: {err}")

    folder = load_area(args.area).processed_dir
    folder.mkdir(parents=True, exist_ok=True)
    terrain, _ = service.area(args.area)
    values = np.array(out["heatmap"]["values"]).reshape(terrain.shape)
    heat = terrain.new_like({"probability": (values / values.sum()).astype("float32")}, kind=KIND_HEATMAP)
    save_grid(heat, folder / "heatmap_model.npz")
    for key, stem in (("smart", "likelihood"), ("lawnmower", "lawnmower"), ("expanding_square", "expanding_square")):
        if out[key] is None:
            continue
        m = Mission.from_dict(out[key])
        save_mission(m, folder / f"{stem}.json")
        for old in folder.glob(f"{stem}_drone*"):
            old.unlink()  # a shorter plan must not leave old batteries behind
        export_mission(m, folder, stem)
        preview_mission(terrain, m, folder / f"{stem}.png", heatmap=heat)
        s = m.stats
        print(f"{stem:17} {s['batteries']} batteries, {s['mission_time_s'] / 60:.0f} min, chance of finding them {s['probability_covered']:.0%}")
    print("saved in", folder)
    if not args.no_web:
        web = REPO_ROOT / "web" / "data" / "plan.json"
        web.parent.mkdir(parents=True, exist_ok=True)
        web.write_text(json.dumps(out, separators=(",", ":")))
        print("saved", web, f"({web.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
