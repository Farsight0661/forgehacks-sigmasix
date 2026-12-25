"""Thousands of simulated searches, side by side.

    python scripts/run_benchmark.py                 # the full run, 1 to 4 drones
    python scripts/run_benchmark.py --role train --cases 5 --out /tmp/try.json   # a quick look

Each case is a random last-seen point, type of person and time missing in a
test park the model never saw. Every method plans one mission for the case.
Then simulated people are placed where the walking simulation says they ended
up, and we record when each method's camera would have spotted each of them.

Same for every method: number of drones, battery, swap time, camera, launch
rules (see sarplanner/planner/launch.py) and luck (the same dice for the same
person). Drones sharing a launch point are not checked for collisions or
take-off spacing, for any method.

People who walked out of the search area count as "not found" for everyone.
The person is assumed to stay put during the search.

Every run is scored twice from the same flights and dice. The main score gives
each pass over someone under trees a fresh chance. The second ("trees_one_chance")
says they are spotted on the first pass or never, because the same branches may
hide them every time. The truth is in between, so quote the two as a range.
"""
import os

os.environ.setdefault("NUMBA_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace

import _setup_path  # noqa: F401
import numpy as np

from sarplanner.config import REPO_ROOT, area_names
from sarplanner.heatmap.model import LikelihoodModel
from sarplanner.heatmap.placeholder import placeholder_heatmap
from sarplanner.heatmap.scenarios import SNAPSHOT_HOURS, Park
from sarplanner.hikers.subjects import SUBJECTS
from sarplanner.planner.baselines import expanding_square_points, lawnmower_points
from sarplanner.planner.flight import SPECS, Airspace, clearance, merge_looks
from sarplanner.planner.launch import MODES, LaunchSites, plan_pattern, plan_smart

METHODS = ("smart", "lawnmower", "expanding_square", "smart_rules", "smart_rings")
LABELS = {
    "smart": "TRACE: trained model + likelihood planner",
    "lawnmower": "Lawnmower sweep of the whole area",
    "expanding_square": "Expanding square from the last-seen point",
    "smart_rules": "Likelihood planner on the hand-written heat map",
    "smart_rings": "Likelihood planner on distance only",
}
# Two stress tests: "odd" people choose their way differently, and "old" people
# follow the first version of the walking rules, which lingered on steep slopes.
# People who behave differently from the ones the model learned from.
ODD_MIX = (0.15, 0.35, 0.10, 0.05, 0.35)

NEVER = 1 << 30  # more looks than anyone gets


def found_minutes(looks, cells, luck, one_chance=False):
    """Minute each person is first spotted (inf = never). ``luck`` decides how
    many looks this person needs, and is shared by every method. ``one_chance``:
    someone under trees who is missed on the first pass is never spotted."""
    out = np.full(len(cells), np.inf)
    ok = cells[:, 0] >= 0
    r, c = cells[ok, 0], cells[ok, 1]
    need = np.floor(np.log(luck[ok]) / np.log(1 - looks.air.see[r, c])).astype(int)
    if one_chance:
        need = np.where((looks.air.terrain["forest"][r, c] == 1) & (need > 0), NEVER, need)
    out[ok] = looks.time_of(r, c, need) / 60
    return out


def run_park(job):
    name, cases, people, horizon, seed, drone_counts, launches, spec = job
    park, model = Park.load(name), LikelihoodModel.load()
    g = park.feats.terrain
    air = Airspace(g, SPECS[spec])
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(cases):
        start = park.last_seen(rng)
        subject = list(SUBJECTS)[int(rng.integers(len(SUBJECTS)))]
        h = int(rng.integers(1, 8))  # 1 to 12 hours missing
        hours = float(SNAPSHOT_HOURS[h])
        fs = park.feats.from_start(start)
        sites = LaunchSites(g, start, fs["travel_h"]).on(air)
        rings = model.rings.share(fs["distance_km"], subject, hours)
        maps = {
            "smart": model.density(park.feats, fs, subject, hours),
            "smart_rules": placeholder_heatmap(g, g.cell_center_lonlat(*start))["probability"].astype("float64"),
            "smart_rings": rings * (park.feats.walk.lake == 0),
        }
        maps = {m: air.spread(p / p.sum()) for m, p in maps.items()}
        flights = {}
        for n in drone_counts:
            patterns = {"lawnmower": lawnmower_points(air, sites.cells[0], n), "expanding_square": expanding_square_points(air, sites.last_seen, n)}
            for launch in launches:
                for m, p in maps.items():
                    flights[m, launch, n] = plan_smart(air, p, sites, horizon, n, launch)
                for m, pts in patterns.items():
                    flights[m, launch, n] = plan_pattern(air, pts, sites, horizon, launch)
        subj = SUBJECTS[subject]
        s1, s2 = (int(x) for x in rng.integers(1 << 30, size=2))
        groups = {
            "main": park.people(start, subj, people, s1)[:, h],
            "odd": park.people(start, replace(subj, behaviour_mix=ODD_MIX, speed=subj.speed * 0.8), people, s2)[:, h],
            "old": park.people(start, subj, people, s1, old_rules=True)[:, h],
        }
        luck = rng.random(people)
        # Where in the map cell each person is, when the camera needs smaller cells.
        part = np.random.default_rng(s1).integers(air.split, size=(people, 2))
        row = {"park": name, "subject": subject, "hours": hours, "inside": int((groups["main"][:, 0] >= 0).sum()), "t": {}}
        for key, sorties in flights.items():
            looks = merge_looks(air, sorties)
            for grp, cells in groups.items():
                where = np.where(cells < 0, -1, air.cells(cells, part))
                row["t"][(grp, *key)] = found_minutes(looks, where, luck)
                row["t"][(grp + "_once", *key)] = found_minutes(looks, where, luck, one_chance=True)
        everything = [s for f in flights.values() for s in f]
        row["clear"], row["high"] = clearance(air, flights["smart", launches[0], drone_counts[0]])
        row["longest_s"] = max(float(s.track[-1, 3]) for s in everything)
        row["last_landing_s"] = max(s.end_s for s in everything)
        rows.append(row)
    return rows


def curve(t, minutes):
    return [round(float(x), 4) for x in np.searchsorted(np.sort(t), minutes, side="right") / len(t)]


def median_or_none(t):
    m = float(np.median(t))
    return round(m, 1) if np.isfinite(m) else None


def sooner(a, b):
    """Of the searches where at least one method found the person: how often a was sooner."""
    any_ = np.isfinite(a) | np.isfinite(b)
    return round(float((a[any_] < b[any_]).mean()), 4)


def git_commit():
    import subprocess

    try:
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "sarplanner", "scripts", "models", "config"], cwd=REPO_ROOT, capture_output=True, text=True, check=True).stdout.strip()
        return head + (" plus uncommitted changes" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cases", type=int, default=120, help="cases per park")
    p.add_argument("--people", type=int, default=30, help="simulated people per case")
    p.add_argument("--horizon", type=float, default=180, help="minutes of searching")
    p.add_argument("--drones", type=int, nargs="+", default=[1, 2, 3, 4])
    p.add_argument("--launch", nargs="+", default=["nearest"], choices=MODES)
    p.add_argument("--spec", default="astro", choices=list(SPECS), help="which drone settings (docs/DRONE.md)")
    p.add_argument("--workers", type=int, default=max((os.cpu_count() or 2) - 1, 1))
    p.add_argument("--seed", type=int, default=2026)
    p.add_argument("--role", default="test", choices=["test", "validation", "train"])
    p.add_argument("--out", default=str(REPO_ROOT / "web" / "data" / "benchmark.json"))
    args = p.parse_args()
    parks, end = area_names(args.role), args.horizon
    # The random numbers of a block of 10 cases depend only on its own seed, so
    # runs with other drone counts or launch rules see exactly the same cases.
    jobs = [
        (name, min(10, args.cases - i), args.people, end, args.seed + 1000 * k + i, args.drones, args.launch, args.spec)
        for k, name in enumerate(parks)
        for i in range(0, args.cases, 10)
    ]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = [r for part in pool.map(run_park, jobs) for r in part]

    minutes = list(range(int(end) + 1))
    rng = np.random.default_rng(0)
    # How sure are we? Redraw whole cases (not single people) 2,000 times.
    draw = rng.integers(len(rows), size=(2000, len(rows)))

    def times(m, launch, n, grp="main"):
        return np.concatenate([r["t"][grp, m, launch, n] for r in rows])

    def share(m, launch, n, minute, grp="main", sel=None):
        return round(float(np.mean([(r["t"][grp, m, launch, n] <= minute).mean() for r in (sel or rows)])), 4)

    def ratio(m, launch, n, minute, grp="main"):
        """TRACE's found share divided by m's, with a 95% range."""
        a, b = (np.array([(r["t"][grp, x, launch, n] <= minute).mean() for r in rows]) for x in ("smart", m))
        d = a[draw].mean(1) / np.maximum(b[draw].mean(1), 1e-9)
        return round(float(a.mean() / max(b.mean(), 1e-9)), 2), [round(float(v), 2) for v in np.percentile(d, [2.5, 97.5])]

    first, n0 = args.launch[0], args.drones[0]
    smart, mower, square = (times(m, first, n0) for m in ("smart", "lawnmower", "expanding_square"))

    def versus(m, launch, n, grp="main"):
        r60, c60 = ratio(m, launch, n, 60, grp)
        r_end, c_end = ratio(m, launch, n, end, grp)
        return {"times_as_many_found_60_min": r60, "range95_60_min": c60, "times_as_many_found_end": r_end, "range95_end": c_end}

    def group(key, grp="main"):
        return {
            str(v): {"cases": len(sel), **{m: share(m, first, n0, end, grp, sel) for m in METHODS}}
            for v in sorted({r[key] for r in rows})
            for sel in [[r for r in rows if r[key] == v]]
        }

    def setup(launch, n):
        others = [m for m in METHODS if m != "smart"]
        a, b = times("smart", launch, n), times("expanding_square", launch, n)
        return {
            "drones": n, "launch": launch,
            "found_60_min": {m: share(m, launch, n, 60) for m in METHODS},
            "found_end": {m: share(m, launch, n, end) for m in METHODS},
            "curves": {m: curve(times(m, launch, n), minutes) for m in ("smart", "lawnmower", "expanding_square")},
            "median_min": {m: median_or_none(times(m, launch, n)) for m in ("smart", "lawnmower", "expanding_square")},
            "smart_vs": {m: versus(m, launch, n) for m in others},
            "trees_one_chance": {
                "found_60_min": {m: share(m, launch, n, 60, "main_once") for m in METHODS},
                "found_end": {m: share(m, launch, n, end, "main_once") for m in METHODS},
                "curves": {m: curve(times(m, launch, n, "main_once"), minutes) for m in ("smart", "lawnmower", "expanding_square")},
                "different_behaviour": {m: share(m, launch, n, end, "odd_once") for m in METHODS},
                "old_walkers": {m: share(m, launch, n, end, "old_once") for m in METHODS},
                "smart_vs": {m: versus(m, launch, n, "main_once") for m in others},
                "by_park": {pk: {m: share(m, launch, n, end, "main_once", [r for r in rows if r["park"] == pk]) for m in METHODS} for pk in parks},
            },
            "faster_share_vs_expanding_square": sooner(a, b), "slower_share_vs_expanding_square": sooner(b, a),
            "by_park": {pk: {m: share(m, launch, n, end, sel=[r for r in rows if r["park"] == pk]) for m in METHODS} for pk in parks},
            "different_behaviour": {m: share(m, launch, n, end, "odd") for m in METHODS},
            "old_walkers": {m: share(m, launch, n, end, "old") for m in METHODS},
        }

    out = {
        "sample": False, "simulated": True, "commit": git_commit(), "seed": args.seed, "spec": {"name": args.spec, **asdict(SPECS[args.spec])}, "role": args.role,
        "n": len(smart), "cases": len(rows), "horizon_min": end, "parks": parks, "minutes": minutes,
        # The first set-up (one drone, nearest road), in the layout the page reads.
        "found_smart": curve(smart, minutes), "found_lawnmower": curve(mower, minutes), "found_expanding_square": curve(square, minutes),
        "median_min_smart": median_or_none(smart), "median_min_lawnmower": median_or_none(mower), "median_min_expanding_square": median_or_none(square),
        "faster_share": sooner(smart, mower), "faster_share_vs_expanding_square": sooner(smart, square),
        "slower_share_vs_expanding_square": sooner(square, smart),
        "in_area_share": round(sum(r["inside"] for r in rows) / len(smart), 4),
        "methods": {m: {"label": LABELS[m], "found_60_min": share(m, first, n0, 60), "found_end": share(m, first, n0, end)} for m in METHODS},
        "smart_vs": {m: versus(m, first, n0) for m in METHODS if m != "smart"},
        "by_park": group("park"), "by_subject": group("subject"), "by_hours_missing": group("hours"),
        "trees_one_chance": {"by_park": group("park", "main_once"), "by_subject": group("subject", "main_once"), "by_hours_missing": group("hours", "main_once")},
        "different_behaviour": {m: {"found_60_min": share(m, first, n0, 60, "odd"), "found_end": share(m, first, n0, end, "odd")} for m in METHODS},
        # Every number of drones and launch rule.
        "setups": [setup(launch, n) for launch in args.launch for n in args.drones],
        "checks": {
            "lowest_clearance_m": round(min(r["clear"] for r in rows), 1), "highest_above_ground_m": round(max(r["high"] for r in rows), 1),
            "longest_flight_min": round(max(r["longest_s"] for r in rows) / 60, 2), "last_landing_min": round(max(r["last_landing_s"] for r in rows) / 60, 2),
        },
        "notes": (
            f"{len(rows)} simulated searches, each scored on {args.people} simulated people ({len(smart)} in all), in {args.role} parks. "
            "Compare methods only at the same number of drones. faster_share counts only searches where at least one of the two methods found the person. "
            "People who left the search area count as not found. The person stays put during the search. The main score gives every pass a fresh chance; trees_one_chance gives one chance only to people under trees. Quote both as a range. Collisions and take-off spacing are not modelled."
        ),
    }
    from pathlib import Path

    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1))
    print(f"{len(rows)} cases, {out['parks']}, commit {out['commit']}\nfound by {end:g} min (by 60 min)")
    print(f"{'launch':8} {'drones':>6} " + " ".join(f"{m:>18}" for m in METHODS) + "   TRACE / square")
    for s in out["setups"]:
        v = s["smart_vs"]["expanding_square"]
        print(f"{s['launch']:8} {s['drones']:6} " + " ".join(f"{s['found_end'][m]:9.3f} ({s['found_60_min'][m]:.3f})" for m in METHODS) + f"   {v['times_as_many_found_end']} {v['range95_end']}")
        o = s["trees_one_chance"]
        v = o["smart_vs"]["expanding_square"]
        print(f"{'  one chance':15} " + " ".join(f"{o['found_end'][m]:9.3f} ({o['found_60_min'][m]:.3f})" for m in METHODS) + f"   {v['times_as_many_found_end']} {v['range95_end']}")
    print(json.dumps(out["checks"]), "\nsaved", path)


if __name__ == "__main__":
    main()
