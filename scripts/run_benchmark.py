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

People who are outside the search area count as "not found" for everyone.
People keep walking during the search until their moving time runs out. The same
flights are also scored on the same people frozen where they were at launch.

Every run is scored twice from the same flights and dice. The main score gives
each pass over someone under trees a fresh chance. The second ("trees_one_chance")
gives them one chance per place, because the same branches may hide them every
time, until they walk on. The truth is in between, so quote the two as a range.
"""
import os

os.environ.setdefault("NUMBA_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

import argparse
import csv
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path

import _setup_path  # noqa: F401
import numpy as np

from sarplanner.config import REPO_ROOT, area_names
from sarplanner.heatmap.model import LikelihoodModel
from sarplanner.heatmap.scenarios import SNAPSHOT_HOURS, Park
from sarplanner.hikers.subjects import SUBJECTS
from sarplanner.planner.belief import Forecast
from sarplanner.planner.baselines import expanding_square_points, lawnmower_points
from sarplanner.planner.flight import SPECS, Airspace, clearance, merge_looks
from sarplanner.planner.launch import MODES, LaunchSites, plan_pattern, plan_smart

METHODS = ("smart", "lawnmower", "expanding_square", "smart_fixed_map", "smart_rings")
LABELS = {
    "smart": "TRACE: trained model + likelihood planner",
    "lawnmower": "Lawnmower sweep of the whole area",
    "expanding_square": "Expanding square from the last-seen point",
    "smart_fixed_map": "TRACE without moving its map on as time passes",
    "smart_rings": "Likelihood planner on distance only",
}
# Two stress tests: "odd" people choose their way differently, and "old" people
# follow the first version of the walking rules, which lingered on steep slopes.
# People who behave differently from the ones the model learned from.
ODD_MIX = (0.15, 0.35, 0.10, 0.05, 0.35)
STEP_S = 30  # how often we note where each walking person is


def found_minutes(looks, places, luck, one_chance=False):
    """Minute each person is first spotted (inf = never).

    ``places[person, step]`` is the small cell the person is in during each
    ``STEP_S`` seconds of the search (one step = they stay put); -1 = outside.
    A look counts only if they are in that cell at that moment. ``luck`` decides how
    many looks a person needs, and is shared by every method. ``one_chance``: someone
    missed under trees is not spotted there again until they walk to another map cell.
    """
    air, k = looks.air, looks.air.split
    cols = air.terrain.cols
    order = np.argsort(looks.when, kind="stable")
    cell, when = looks.cell[order], looks.when[order]
    step = np.minimum((when / STEP_S).astype(int), places.shape[1] - 1)
    see, trees = air.see.ravel(), air.terrain["forest"].ravel() == 1
    out = np.full(len(places), np.inf)
    for i, path in enumerate(places):
        missed, last_cell, last_time, used = 1.0, -1, -1e9, None
        for j in np.nonzero(path[step] == cell)[0]:
            c = cell[j]
            if c != last_cell and when[j] - last_time < 60:
                continue  # still the same pass, they just stepped into the next cell
            last_cell, last_time = c, when[j]
            if one_chance and trees[c]:
                here = (c // cols // k, c % cols // k)
                if used == here:
                    continue
                used = here
            missed *= 1 - see[c]
            if missed < luck[i]:
                out[i] = when[j] / 60
                break
    return out


def small_cells(air, cells, part):
    """Map cells (..., 2) to small-cell indexes; -1 stays -1."""
    fine = cells * air.split + part
    return np.where(cells[..., 0] < 0, -1, fine[..., 0] * air.terrain.cols + fine[..., 1])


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
        forecast = model.forecast(park.feats, fs, subject, hours, horizon).on(air)
        dry = park.feats.walk.lake == 0
        maps = {
            "smart": forecast,
            "smart_fixed_map": Forecast([hours], forecast.maps[:1]),
            "smart_rings": Forecast(forecast.hours, [model.rings.share(fs["distance_km"], subject, t) * dry for t in forecast.hours]).on(air),
        }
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
        # The same walks as before launch, simply carried on during the search.
        clock = hours + np.arange(int(horizon * 60 / STEP_S) + 1) * STEP_S / 3600
        odd = replace(subj, behaviour_mix=ODD_MIX, speed=subj.speed * 0.8)
        walks = {
            "main": park.people(start, subj, people, s1, hours=clock),
            "odd": park.people(start, odd, people, s2, hours=clock),
            "old": park.people(start, subj, people, s1, old_rules=True, hours=clock),
        }
        luck = rng.random(people)
        # Where in the map cell each person is, when the camera needs smaller cells.
        part = np.random.default_rng(s1).integers(air.split, size=(people, 1, 2))
        places = {grp: small_cells(air, w, part) for grp, w in walks.items()}
        main = walks["main"]
        row = {
            "park": name, "subject": subject, "hours": hours, "inside": int((main[:, 0, 0] >= 0).sum()), "t": {},
            "last_seen": g.cell_center_lonlat(*start), "launch": g.cell_center_lonlat(*(sites.cells[0] // air.split)),
            "seed": seed, "case_in_block": i, "luck": luck,
            "still_walking": float((main[:, 0] != main[:, -1]).any(1).mean()),
        }
        # Positions every 10 minutes, for the published data.
        every = main[:, :: 600 // STEP_S]
        lon, lat = g.cell_center_lonlat(every[..., 0], every[..., 1])
        row["where"] = np.where((every[..., 0] < 0)[..., None], np.nan, np.stack([lat, lon], -1)).astype("float32")
        for key, sorties in flights.items():
            looks = merge_looks(air, sorties)
            for grp, spots in places.items():
                for moves, x in (("move", spots), ("stay", spots[:, :1])):
                    for view in ("fresh", "once"):
                        row["t"][(grp, moves, view, *key)] = found_minutes(looks, x, luck, view == "once")
        everything = [s for f in flights.values() for s in f]
        row["clear"], row["high"] = clearance(air, flights["smart", launches[0], drone_counts[0]])
        row["longest_s"] = max(float(s.track[-1, 3]) for s in everything)
        row["last_landing_s"] = max(s.end_s for s in everything)
        row["batteries"] = max(sum(s.drone == 1 for s in f) for f in flights.values())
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


def save_data(folder: Path, rows, args, commit: str):
    """Every simulated search and person behind the summary. Output only."""
    folder.mkdir(parents=True, exist_ok=True)

    def table(name, head, lines):
        # mtime=0 so the same run gives the same file, byte for byte
        with open(folder / name, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as z:
            text = [f"# commit {commit}, seed {args.seed}, drone settings {args.spec}, {args.horizon:g} minutes\n"]
            class Lines:
                write = text.append
            w = csv.writer(Lines, lineterminator="\n")
            w.writerow(head)
            w.writerows(lines)
            z.write("".join(text).encode())

    f6 = lambda v: "" if not np.isfinite(v) else f"{v:.6f}"
    table("searches.csv.gz", ["search", "park", "person_type", "hours_missing", "last_seen_lat", "last_seen_lon", "launch_lat", "launch_lon", "block_seed", "case_in_block"], (
        [k, r["park"], r["subject"], r["hours"], f6(r["last_seen"][1]), f6(r["last_seen"][0]), f6(r["launch"][1]), f6(r["launch"][0]), r["seed"], r["case_in_block"]] for k, r in enumerate(rows)))
    keys = [k for k in rows[0]["t"] if k[0] == "main"]
    for grp, name in (("main", "people"), ("odd", "people_other_habits"), ("old", "people_first_rules")):
        table(f"{name}.csv.gz", ["search", "person", "luck"] + ["_".join([m, launch, f"{n}drones", moves, view]) for _, moves, view, m, launch, n in keys], (
            [k, i, f"{r['luck'][i]:.6f}"] + [f"{t:.2f}" if np.isfinite(t) else "" for t in (r["t"][(grp, *key[1:])][i] for key in keys)]
            for k, r in enumerate(rows) for i in range(args.people)))
    steps = rows[0]["where"].shape[1]
    table("walks.csv.gz", ["search", "person", "minute", "lat", "lon"], (
        [k, i, 10 * s, *(f"{v:.5f}" if np.isfinite(v) else "" for v in r["where"][i, s])]
        for k, r in enumerate(rows) for i in range(args.people) for s in range(steps)))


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
    p.add_argument("--data", help="folder to save every search and every person in (see data/simulations/README.md)")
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
    marks = sorted({m for m in (60, 180) if m < end} | {int(end)})  # the times we quote
    rng = np.random.default_rng(0)
    # How sure are we? Redraw whole cases (not single people) 2,000 times.
    draw = rng.integers(len(rows), size=(2000, len(rows)))
    first, n0 = args.launch[0], args.drones[0]
    shown = ("smart", "lawnmower", "expanding_square")

    def result(moves):
        """Every score for people who may walk on ("move") or who stay put ("stay")."""

        def times(m, launch, n, view="fresh", grp="main"):
            return np.concatenate([r["t"][grp, moves, view, m, launch, n] for r in rows])

        def per_case(m, launch, n, minute, view, grp="main", sel=None):
            return np.array([(r["t"][grp, moves, view, m, launch, n] <= minute).mean() for r in (sel or rows)])

        def share(m, launch, n, minute, view="fresh", grp="main", sel=None):
            return round(float(per_case(m, launch, n, minute, view, grp, sel).mean()), 4)

        def ratio(m, launch, n, minute, view):
            """TRACE's found share divided by m's, with a 95% range."""
            a, b = (per_case(x, launch, n, minute, view) for x in ("smart", m))
            d = a[draw].mean(1) / np.maximum(b[draw].mean(1), 1e-9)
            return round(float(a.mean() / max(b.mean(), 1e-9)), 2), [round(float(v), 2) for v in np.percentile(d, [2.5, 97.5])]

        def versus(m, launch, n, view="fresh"):
            out = {"by_minute": {}}
            for minute in marks:
                r, c = ratio(m, launch, n, minute, view)
                out["by_minute"][str(minute)] = {"times_as_many_found": r, "range95": c}
                name = {60: "60_min", marks[-1]: "end"}.get(minute)
                if name:
                    out[f"times_as_many_found_{name}"], out[f"range95_{name}"] = r, c
            return out

        def group(key, view="fresh"):
            return {
                str(v): {"cases": len(sel), **{m: share(m, first, n0, end, view, sel=sel) for m in METHODS}}
                for v in sorted({r[key] for r in rows})
                for sel in [[r for r in rows if r[key] == v]]
            }

        def view_of(launch, n, view):
            at = lambda minute, grp="main", sel=None: {m: share(m, launch, n, minute, view, grp, sel) for m in METHODS}
            return {
                "found_60_min": at(60), "found_end": at(end), "found_at": {str(k): at(k) for k in marks},
                "curves": {m: curve(times(m, launch, n, view), minutes) for m in shown},
                "median_min": {m: median_or_none(times(m, launch, n, view)) for m in shown},
                "smart_vs": {m: versus(m, launch, n, view) for m in METHODS if m != "smart"},
                "by_park": {pk: at(end, sel=[r for r in rows if r["park"] == pk]) for pk in parks},
                "different_behaviour": at(end, "odd"), "old_walkers": at(end, "old"),
            }

        def setup(launch, n):
            a, b = times("smart", launch, n), times("expanding_square", launch, n)
            return {
                "drones": n, "launch": launch, **view_of(launch, n, "fresh"), "trees_one_chance": view_of(launch, n, "once"),
                "faster_share_vs_expanding_square": sooner(a, b), "slower_share_vs_expanding_square": sooner(b, a),
            }

        smart, mower, square = (times(m, first, n0) for m in shown)
        return {
            # The first set-up (one drone, nearest road), in the layout the page reads.
            "found_smart": curve(smart, minutes), "found_lawnmower": curve(mower, minutes), "found_expanding_square": curve(square, minutes),
            "median_min_smart": median_or_none(smart), "median_min_lawnmower": median_or_none(mower), "median_min_expanding_square": median_or_none(square),
            "faster_share": sooner(smart, mower), "faster_share_vs_expanding_square": sooner(smart, square),
            "slower_share_vs_expanding_square": sooner(square, smart),
            "methods": {m: {"label": LABELS[m], "found_60_min": share(m, first, n0, 60), "found_end": share(m, first, n0, end)} for m in METHODS},
            "smart_vs": {m: versus(m, first, n0) for m in METHODS if m != "smart"},
            "by_park": group("park"), "by_subject": group("subject"), "by_hours_missing": group("hours"),
            "trees_one_chance": {"by_park": group("park", "once"), "by_subject": group("subject", "once"), "by_hours_missing": group("hours", "once")},
            "different_behaviour": {m: {"found_60_min": share(m, first, n0, 60, grp="odd"), "found_end": share(m, first, n0, end, grp="odd")} for m in METHODS},
            # Every number of drones and launch rule.
            "setups": [setup(launch, n) for launch in args.launch for n in args.drones],
        }

    n_people = len(rows) * args.people
    out = {
        "sample": False, "simulated": True, "commit": git_commit(), "command": " ".join(["python", "scripts/run_benchmark.py", *sys.argv[1:]]),
        "seed": args.seed, "spec": {"name": args.spec, **asdict(SPECS[args.spec])}, "role": args.role,
        "n": n_people, "cases": len(rows), "horizon_min": end, "parks": parks, "minutes": minutes,
        "in_area_share": round(sum(r["inside"] for r in rows) / n_people, 4),
        "walked_on_during_search_share": round(float(np.mean([r["still_walking"] for r in rows])), 4),
        # People may walk on during the search. "stay_put" scores the same flights on
        # the same people frozen where they were at launch.
        **result("move"), "stay_put": result("stay"),
        "checks": {
            "lowest_clearance_m": round(min(r["clear"] for r in rows), 1), "highest_above_ground_m": round(max(r["high"] for r in rows), 1),
            "longest_flight_min": round(max(r["longest_s"] for r in rows) / 60, 2), "last_landing_min": round(max(r["last_landing_s"] for r in rows) / 60, 2),
            "most_batteries_per_drone": max(r["batteries"] for r in rows),
        },
        "notes": (
            f"{len(rows)} simulated searches, each scored on {args.people} simulated people ({n_people} in all), in {args.role} parks. "
            "Compare methods only at the same number of drones. faster_share counts only searches where at least one of the two methods found the person. "
            "People outside the search area can't be found. The main numbers let people walk on during the search; stay_put freezes them at launch. "
            "The main score gives every pass a fresh chance; trees_one_chance gives one chance per place to people under trees. Quote both as a range. "
            "Collisions and take-off spacing are not modelled, and charged batteries never run out."
        ),
    }
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1))
    if args.data:
        save_data(Path(args.data), rows, args, out["commit"])
    print(f"{len(rows)} cases, {out['parks']}, commit {out['commit']}\nfound by {end:g} min (by 60 min)")
    print(f"{'launch':8} {'drones':>6} " + " ".join(f"{m:>18}" for m in METHODS) + "   TRACE / square")
    for who, block in (("people may walk on", out), ("same people, staying put", out["stay_put"])):
        print(who)
        for one in block["setups"]:
            for name, o in ((f"{one['launch']:8} {one['drones']:6}", one), (f"{'  one chance':15}", one["trees_one_chance"])):
                v = o["smart_vs"]["expanding_square"]
                print(f"{name} " + " ".join(f"{o['found_end'][m]:9.3f} ({o['found_60_min'][m]:.3f})" for m in METHODS) + f"   {v['times_as_many_found_end']} {v['range95_end']}")
    print(json.dumps(out["checks"]), "\nsaved", path)


if __name__ == "__main__":
    main()
