"""How should TRACE value a second pass over the same trees?

    python scripts/check_repeat_trees.py

Tries ``fresh_trees`` 1 (every pass is a fresh chance), 0.5 (equal belief in both)
and 0 (one chance only) on the training and validation parks, never the test
parks. Same cases, people and dice each time, one drone, scored on people who may
walk on and on people who stay put.
"""
import _setup_path  # noqa: F401
import run_benchmark as bench  # first: it sets the thread limits

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np

from sarplanner.config import REPO_ROOT, area_names

WEIGHTS = (1.0, 0.5, 0.0)
MINUTES = (30, 60, 180)
VIEWS = {f"{who}, {name}": ("main", moves, view) for who, moves in (("walking on", "move"), ("staying put", "stay")) for name, view in (("fresh chance", "fresh"), ("one chance", "once"))}


def job(a):
    w, park, cases, seed = a
    bench.SPECS["trial"] = replace(bench.SPECS["astro"], fresh_trees=w)
    return w, bench.run_park((park, cases, 30, 180, seed, [1], ["nearest"], "trial"))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cases", type=int, default=10, help="cases per park")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--out", default=str(REPO_ROOT / "results" / "repeat_trees_training_parks.json"))
    args = p.parse_args()
    parks = area_names("train") + area_names("validation")
    jobs = [(w, park, args.cases, 77 + 1000 * k) for k, park in enumerate(parks) for w in WEIGHTS]
    rows = {w: [] for w in WEIGHTS}
    with ProcessPoolExecutor(args.workers) as pool:
        for w, r in pool.map(job, jobs):
            rows[w] += r
    draw = np.random.default_rng(0).integers(len(rows[1.0]), size=(2000, len(rows[1.0])))

    def shares(w, view, method, minute):
        return np.array([(r["t"][(*VIEWS[view], method, "nearest", 1)] <= minute).mean() for r in rows[w]])

    out = {"commit": bench.git_commit(), "parks": parks, "cases": len(rows[1.0]), "people_per_case": 30, "drones": 1, "found": {}, "change_from_weight_1": {}}
    for view in VIEWS:
        out["found"][view] = {f"TRACE, fresh_trees {w:g}": {str(m): round(float(shares(w, view, "smart", m).mean()), 4) for m in MINUTES} for w in WEIGHTS}
        out["found"][view]["expanding_square"] = {str(m): round(float(shares(1.0, view, "expanding_square", m).mean()), 4) for m in MINUTES}
        for w in WEIGHTS[1:]:
            for m in MINUTES:
                d = shares(w, view, "smart", m) - shares(1.0, view, "smart", m)
                lo, hi = np.percentile(d[draw].mean(1), [2.5, 97.5])
                out["change_from_weight_1"].setdefault(view, {}).setdefault(f"{w:g}", {})[str(m)] = [round(float(v), 4) for v in (d.mean(), lo, hi)]
    with open(args.out, "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
