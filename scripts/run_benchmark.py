"""Thousands of simulated searches, side by side.

    python scripts/run_benchmark.py                 # the full run
    python scripts/run_benchmark.py --cases 10      # a quick look

Each case is a random last-seen point, type of person and time missing in a
test park the model never saw. Every method plans one mission for the case.
Then simulated people are placed where the walking simulation says they ended
up, and we record when each method's camera would have spotted each of them.

Same for every method: drone, battery, swap time, camera, launch point (the
road nearest the last-seen point) and luck (the same dice for the same person).

People who walked out of the search area count as "not found" for everyone.
The person is assumed to stay put during the search.
"""
import os

os.environ.setdefault("NUMBA_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import _setup_path  # noqa: F401
import numpy as np

from sarplanner.config import REPO_ROOT, area_names
from sarplanner.heatmap.model import LikelihoodModel
from sarplanner.heatmap.placeholder import placeholder_heatmap
from sarplanner.heatmap.scenarios import SNAPSHOT_HOURS, Park
from sarplanner.hikers.subjects import SUBJECTS
from sarplanner.planner.baselines import expanding_square_points, fly_pattern, lawnmower_points
from sarplanner.planner.flight import MAX_LOOKS, Airspace, clearance, merge_looks
from sarplanner.planner.likelihood import plan_mission

METHODS = ("smart", "lawnmower", "expanding_square", "smart_rules", "smart_rings")
LABELS = {
    "smart": "TRACE: trained model + likelihood planner",
    "lawnmower": "Lawnmower sweep of the whole area",
    "expanding_square": "Expanding square from the last-seen point",
    "smart_rules": "Likelihood planner on the hand-written heat map",
    "smart_rings": "Likelihood planner on distance only",
}
# People who behave differently from the ones the model learned from.
ODD_MIX = (0.15, 0.35, 0.10, 0.05, 0.35)


def nearest_road(terrain, start):
    road = np.argwhere(terrain["road"] == 1)
    return road[np.hypot(*(road - start).T).argmin()] if len(road) else np.asarray(start)


def found_minutes(looks, cells, luck):
    """Minute each person is first spotted (inf = never). ``luck`` decides how
    many looks this person needs, and is shared by every method."""
    out = np.full(len(cells), np.inf)
    ok = cells[:, 0] >= 0
    r, c = cells[ok, 0], cells[ok, 1]
    need = np.floor(np.log(luck[ok]) / np.log(1 - looks.air.see[r, c])).astype(int)
    t = np.where(need < MAX_LOOKS, looks.times[r, c, np.minimum(need, MAX_LOOKS - 1)], np.inf)
    out[ok] = t / 60
    return out


def run_park(job):
    name, cases, people, horizon, seed = job
    park, model = Park.load(name), LikelihoodModel.load()
    g = park.feats.terrain
    air = Airspace(g)
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(cases):
        start = park.last_seen(rng)
        subject = list(SUBJECTS)[int(rng.integers(len(SUBJECTS)))]
        h = int(rng.integers(1, 8))  # 1 to 12 hours missing
        hours = float(SNAPSHOT_HOURS[h])
        home = nearest_road(g, start)
        fs = park.feats.from_start(start)
        rings = model.rings.share(fs["distance_km"], subject, hours)
        maps = {
            "smart": model.density(park.feats, fs, subject, hours),
            "smart_rules": placeholder_heatmap(g, g.cell_center_lonlat(*start))["probability"].astype("float64"),
            "smart_rings": rings * (park.feats.walk.lake == 0),
        }
        flights = {m: plan_mission(air, p / p.sum(), home, horizon)[0] for m, p in maps.items()}
        flights["lawnmower"] = fly_pattern(air, lawnmower_points(air, home), home, horizon)
        flights["expanding_square"] = fly_pattern(air, expanding_square_points(air, start), home, horizon)
        subj = SUBJECTS[subject]
        s1, s2 = (int(x) for x in rng.integers(1 << 30, size=2))
        groups = {
            "main": park.people(start, subj, people, s1)[:, h],
            "odd": park.people(start, replace(subj, behaviour_mix=ODD_MIX, speed=subj.speed * 0.8), people, s2)[:, h],
        }
        luck = rng.random(people)
        row = {"park": name, "subject": subject, "hours": hours, "inside": int((groups["main"][:, 0] >= 0).sum())}
        for m in METHODS:
            looks = merge_looks(air, flights[m])
            for grp, cells in groups.items():
                row[f"{grp}/{m}"] = found_minutes(looks, cells, luck)
        lo, hi = clearance(air, flights["smart"])
        row["clear"], row["high"] = lo, hi
        row["longest_s"] = max(float(s.track[-1, 3]) for s in flights["smart"])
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


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cases", type=int, default=120, help="cases per park")
    p.add_argument("--people", type=int, default=30, help="simulated people per case")
    p.add_argument("--horizon", type=float, default=180, help="minutes of searching")
    p.add_argument("--workers", type=int, default=max((os.cpu_count() or 2) - 1, 1))
    p.add_argument("--seed", type=int, default=2026)
    p.add_argument("--role", default="test", choices=["test", "validation"])
    p.add_argument("--out", default=str(REPO_ROOT / "web" / "data" / "benchmark.json"))
    args = p.parse_args()
    parks = area_names(args.role)
    chunk = 10
    jobs = [
        (name, min(chunk, args.cases - i), args.people, args.horizon, args.seed + 1000 * k + i)
        for k, name in enumerate(parks)
        for i in range(0, args.cases, chunk)
    ]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = [r for part in pool.map(run_park, jobs) for r in part]

    minutes = list(range(int(args.horizon) + 1))
    t = {f"{g}/{m}": np.concatenate([r[f"{g}/{m}"] for r in rows]) for g in ("main", "odd") for m in METHODS}
    smart, mower, square = (t[f"main/{m}"] for m in ("smart", "lawnmower", "expanding_square"))
    n = len(smart)

    def by_minute(x, minute):
        return float((x <= minute).mean())

    # How sure are we? Redraw whole cases (not single people) 2,000 times.
    rng = np.random.default_rng(0)
    per_case = {m: np.array([[(r[f"main/{m}"] <= q).mean() for q in (60, args.horizon)] for r in rows]) for m in METHODS}
    draw = rng.integers(len(rows), size=(2000, len(rows)))

    def interval(a, b, j):
        ratio = per_case[a][draw, j].mean(1) / np.maximum(per_case[b][draw, j].mean(1), 1e-9)
        return [round(float(v), 2) for v in np.percentile(ratio, [2.5, 97.5])]

    def group(key):
        out = {}
        for v in sorted({r[key] for r in rows}):
            sel = [r for r in rows if r[key] == v]
            out[str(v)] = {"cases": len(sel), **{m: round(float(np.mean([(r[f"main/{m}"] <= args.horizon).mean() for r in sel])), 4) for m in METHODS}}
        return out

    end = args.horizon
    out = {
        "sample": False, "simulated": True, "n": n, "cases": len(rows), "horizon_min": end, "parks": parks, "minutes": minutes,
        "found_smart": curve(smart, minutes), "found_lawnmower": curve(mower, minutes), "found_expanding_square": curve(square, minutes),
        "median_min_smart": median_or_none(smart), "median_min_lawnmower": median_or_none(mower), "median_min_expanding_square": median_or_none(square),
        "faster_share": sooner(smart, mower), "faster_share_vs_expanding_square": sooner(smart, square),
        "slower_share_vs_expanding_square": sooner(square, smart),
        "in_area_share": round(sum(r["inside"] for r in rows) / n, 4),
        "methods": {
            m: {"label": LABELS[m], "found_60_min": round(by_minute(t[f"main/{m}"], 60), 4), "found_end": round(by_minute(t[f"main/{m}"], end), 4)}
            for m in METHODS
        },
        "smart_vs": {
            m: {"times_as_many_found_60_min": round(by_minute(smart, 60) / max(by_minute(t[f"main/{m}"], 60), 1e-9), 2), "range95_60_min": interval("smart", m, 0),
                "times_as_many_found_end": round(by_minute(smart, end) / max(by_minute(t[f"main/{m}"], end), 1e-9), 2), "range95_end": interval("smart", m, 1)}
            for m in METHODS if m != "smart"
        },
        "by_park": group("park"), "by_subject": group("subject"), "by_hours_missing": group("hours"),
        "different_behaviour": {m: {"found_60_min": round(by_minute(t[f"odd/{m}"], 60), 4), "found_end": round(by_minute(t[f"odd/{m}"], end), 4)} for m in METHODS},
        "checks": {
            "lowest_clearance_m": round(min(r["clear"] for r in rows), 1), "highest_above_ground_m": round(max(r["high"] for r in rows), 1),
            "longest_flight_min": round(max(r["longest_s"] for r in rows) / 60, 2),
        },
        "notes": (
            "Every lost person here is simulated, in parks the model never saw. faster_share counts only searches where at least one "
            "of the two methods found the person. People who left the search area count as not found. The person stays put during the search."
        ),
    }
    from pathlib import Path

    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1))
    show = {k: v for k, v in out.items() if k not in ("minutes", "found_smart", "found_lawnmower", "found_expanding_square")}
    print(json.dumps(show, indent=1))
    print("saved", path)


if __name__ == "__main__":
    main()
