"""Compare the simulated lost people with published search statistics.

    python scripts/check_hikers.py

Uses only the training and validation parks, so the test parks stay unseen.
"""
import argparse
import json

import _setup_path  # noqa: F401
import numpy as np

from sarplanner.config import REPO_ROOT, area_names, load_area
from sarplanner.formats import load_grid
from sarplanner.hikers.simulate import WalkMap, random_last_seen, simulate
from sarplanner.hikers.subjects import PUBLISHED, SUBJECTS


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--starts", type=int, default=12, help="last-seen points per park")
    p.add_argument("--people", type=int, default=500, help="people per point and type")
    p.add_argument("--out", default=str(REPO_ROOT / "results" / "hiker_check.json"))
    args = p.parse_args()
    dist = {s: [] for s in SUBJECTS}
    level = {s: [] for s in SUBJECTS}
    path = {s: [] for s in SUBJECTS}
    for name in area_names("train") + area_names("validation"):
        g = load_grid(load_area(name).processed_dir / "terrain_wide.npz")
        walk = WalkMap.from_terrain(g)
        rng = np.random.default_rng(7)
        for i in range(args.starts):
            start = random_last_seen(walk, rng, (g.rows // 2, g.cols // 2))
            for s, subj in SUBJECTS.items():
                end = simulate(walk, start, subj, args.people, seed=1000 * i)[:, -1]
                ok = end[:, 0] >= 0
                d = np.where(ok, np.hypot(end[:, 0] - start[0], end[:, 1] - start[1]) * g.cell_size_m / 1000, np.inf)
                dist[s].append(d)
                dz = walk.elev[end[ok, 0], end[ok, 1]] - walk.elev[start]
                level[s].append(dz)
                path[s].append(walk.path[end[ok, 0], end[ok, 1]] | walk.water[end[ok, 0], end[ok, 1]])
    report = {}
    for s in SUBJECTS:
        d = np.sort(np.concatenate(dist[s]))
        q = {k: float(d[int(k / 100 * len(d))]) for k in (25, 50, 75, 95)}
        dz = np.concatenate(level[s])
        report[s] = {
            "people": len(d),
            "distance_km": {k: (round(v, 2) if np.isfinite(v) else "left the 16 km map") for k, v in q.items()},
            "uphill": round(float((dz > 15).mean()), 2),
            "downhill": round(float((dz < -15).mean()), 2),
            "same_level": round(float((abs(dz) <= 15).mean()), 2),
            "on_linear_feature": round(float(np.concatenate(path[s]).mean()), 2),
            "published": PUBLISHED[s],
        }
        print(f"{s}: {json.dumps(report[s])}")
    from pathlib import Path

    out = Path(args.out)
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
