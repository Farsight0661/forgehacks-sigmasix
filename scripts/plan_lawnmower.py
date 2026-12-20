"""Plan the baseline lawnmower sweep and export it for QGroundControl / PX4.

    python scripts/plan_lawnmower.py --area demo
    python scripts/plan_lawnmower.py --area demo --swath 100 --agl 80
"""
import argparse

import _setup_path  # noqa: F401
from sarplanner.config import load_area
from sarplanner.formats import load_grid, save_mission
from sarplanner.mission.export import export_mission
from sarplanner.planner.coverage import probability_covered
from sarplanner.planner.lawnmower import plan_lawnmower
from sarplanner.viz import preview_mission


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--area", default="demo")
    p.add_argument("--swath", type=float, default=150.0, help="width the camera sees on the ground, m")
    p.add_argument("--agl", type=float, default=100.0, help="height above ground, m")
    p.add_argument("--speed", type=float, default=10.0, help="cruise speed, m/s")
    p.add_argument("--heatmap", default="heatmap_placeholder.npz", help="heat map file to score against")
    args = p.parse_args()
    area = load_area(args.area)
    out = area.processed_dir
    terrain = load_grid(out / "terrain.npz")
    home = area.home or area.last_known_point
    m = plan_lawnmower(terrain, home, swath_m=args.swath, agl_m=args.agl, cruise_speed_mps=args.speed)

    hm = None
    hm_path = out / args.heatmap
    if hm_path.exists():
        hm = load_grid(hm_path)
        m.stats["probability_covered"] = round(probability_covered(hm, m.drones, args.swath), 4)

    print(f"  saved {save_mission(m, out / 'lawnmower.json')}")
    for f in export_mission(m, out, "lawnmower"):
        print(f"  saved {f}")
    print(f"  saved {preview_mission(terrain, m, out / 'lawnmower.png', heatmap=hm)}")
    s = m.stats
    print(f"  {len(m.drones[0].waypoints)} waypoints, {s['distance_m'] / 1000:.1f} km, "
          f"{s['flight_time_s'] / 60:.0f} min at {args.speed:g} m/s"
          + (f", sees {s['probability_covered']:.0%} of the probability" if "probability_covered" in s else ""))


if __name__ == "__main__":
    main()
