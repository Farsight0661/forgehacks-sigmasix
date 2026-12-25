# TRACE: a search and rescue drone planner that looks in the likely places first

ForgeHacks December 2026 · team sigmasix

When someone goes missing, drones usually fly a "lawnmower" sweep: back and
forth over the whole area, giving every spot the same attention. This project
plans a flight that checks the **most likely spots first**, keeps a safe height
over hills, and fits in one battery.

How it works:

1. **Map**: download real elevation (USGS 3DEP) and trails, roads, water
   and buildings (OpenStreetMap) and tree cover (ESA WorldCover 2021 satellite map),
   and combine them into one grid.
2. **Predict**: a model we trained turns the grid, the last-seen point, the type
   of person and the hours missing into a heat map of where they probably are.
3. **Plan**: fly to the hot spots first. After each battery with nothing found,
   update the heat map and plan the next one.
4. **Fly**: export a MAVLink mission and fly it in the PX4 + Gazebo simulator.
5. **Show**: a 3D view of the terrain, heat map and path (CesiumJS).

Several drones can share one search: ask for 2 to 6 and they split the heat map.

## Does it work?

> **The numbers below are being replaced.** They used guessed camera settings and a tree
> map that missed many trees. Please don't quote them. New ones are on the way.

We planned **360 simulated searches** in three parks the model had never seen,
and scored each on 30 simulated people (10,800 in all). Every method had the same
drones, batteries and launch point. Share of people found within 3 hours:

| Drones | **TRACE** | Expanding square from the last-seen point | Lawnmower sweep of the whole 8 km area |
|---|---|---|---|
| 1 | **51%** | 39% | 10% |
| 2 | **61%** | 48% | 23% |
| 3 | **67%** | 55% | 32% |
| 4 | **70%** | 59% | 40% |

The expanding square is a standard pattern and the fairer comparison, because it
also starts where the person was last seen. TRACE found 1.32 times as many people
as the square with one drone, falling to 1.19 times with four. Allowing for the
stress tests below, call it 1.2 to 1.3 times with one drone. The square still
got there first in about a third of the searches that either of them solved.

About 15% of the simulated people had left the search area, so no method could
score above 85%.

Part of the gain comes from the planner and part from the trained model. The same
planner with a simple "distance from last seen" map finds 45% with one drone, so
the model adds about 15% more people. That gain depends on our walking rules:
with people who follow our first version of the rules it was only 2%.

As a predictor, the model needs to search 1.7% of the map to reach half of the
people still in the area. Distance alone needs 4.1% and our first hand-written
rules needed 7.5%.

What this does **not** show:

* **The lost people are simulated.** Their walking is tuned to published
  statistics from real searches (`results/hiker_check.json` compares them), but
  the model learned from the same kind of simulation it was tested on. When the
  test people followed different walking rules, TRACE still led the square with
  one drone, by 1.19 times (our first, flawed rules) and 1.28 times (other
  habits). No real search has been tested.
* Our simulated hikers end up on trails, roads or streams more often than real
  ones did (55% against 42%). That probably helps TRACE.
* Avoiding steep ground is partly our choice; see `results/README.md`.
* The heat map can be too tightly packed around the last-seen point after the
  first few hours, including at the Bear Lake demo spot.
* **Camera and drone numbers are assumptions**, listed in `DroneSpec` in
  `sarplanner/planner/flight.py`: for example an 85% chance of spotting someone in
  the open on one pass, and 50% under trees.
* The person is assumed to stay put while the drone searches. Collisions between
  drones and take-off spacing are not modelled.
* Next to cliffs the drone can be up to about 270 m above the ground below it.
  US rules normally cap drones at about 120 m, so a real flight there needs
  permission or a lower, slower route.

The launch point barely matters. On the training parks only, we tried up to 12
roadside spots, moving between batteries, and carrying the drone in on foot, and
none helped. Even launching from the last-seen point itself at no cost would add
only 0.5 percentage points for TRACE and 1.4 for the square (64 cases, training
and validation parks). So TRACE launches from the nearest road.

A second run of the whole test, from a fresh terrain download, gave the same
results (commit 1aeb872).

Details: `web/data/benchmark.json`, `results/`, and `docs/API.md`.

## Quick start

Windows step-by-step (installing Python and so on): **[docs/SETUP_WINDOWS.md](docs/SETUP_WINDOWS.md)**.

```bash
python -m venv .venv
# Windows:      .venv\Scripts\activate
# Mac / Linux:  source .venv/bin/activate
pip install -r requirements.txt

python scripts/serve.py                        # then open http://localhost:8000
python -m pytest                               # run the tests
```

The trained model and the demo area's terrain are included, so this works
without downloading anything else. To plan one search and get files to look at
or fly, run `python scripts/plan_search.py`; results land in
`data/processed/demo/`.

## What's where

| Path | What it is | Owner |
|---|---|---|
| `config/areas.yaml` | Named search areas (bounding box, cell size, last known point) | everyone |
| `scripts/` | Commands you run (see below) | everyone |
| `sarplanner/formats/` | Read/write the two shared file formats. **Start here** | everyone |
| `sarplanner/data/` | Download elevation + OSM and build the terrain grid | data |
| `sarplanner/hikers/` | Simulated lost people, and the published numbers they are tuned to | ML |
| `sarplanner/heatmap/` | The trained heat map (`model.py`). `placeholder.py` is the old hand-written one, kept to compare | ML |
| `sarplanner/planner/` | `likelihood.py` is our planner, `baselines.py` the patterns it is compared with, `flight.py` how the drone flies and sees | planner |
| `sarplanner/service.py` | Answers plan requests from the web page | everyone |
| `models/` | The trained model and the demo terrain | ML |
| `results/` | Scores from the tests | everyone |
| `web/` | The web page (`web/data/` holds the files it reads) | front end |
| `sarplanner/mission/` | Export waypoints to QGroundControl `.plan` / MAVLink `.waypoints` | sim |
| `sarplanner/viz.py` | Quick preview pictures | everyone |
| `sim/` | Notes for running PX4 + Gazebo (WSL2 on Windows) | sim |
| `viewer/` | CesiumJS 3D view | viewer |
| `tests/` | Automatic checks (`python -m pytest`) | everyone |
| `docs/API.md` | What the web page sends and gets back | everyone |
| `docs/FILE_FORMATS.md` | **The contract between parts**: grid file and waypoint list | everyone |
| `data/` | Downloads and outputs (not saved to git) | |

## Scripts

All scripts take `--area NAME` (from `config/areas.yaml`, default `demo`).
Add `--help` to any of them for options.

| Command | Does |
|---|---|
| `python scripts/serve.py` | Runs TRACE at http://localhost:8000 |
| `python scripts/plan_search.py` | Plans one search; saves waypoints, QGroundControl files and pictures |
| `python scripts/prepare_parks.py` | Downloads the terrain of all 11 parks (needed for the next four) |
| `python scripts/check_hikers.py` | Compares simulated people with published statistics |
| `python scripts/train_model.py` | Trains the model (about 4 minutes) |
| `python scripts/evaluate_model.py` | Scores the model on unseen parks (about 10 minutes) |
| `python scripts/run_benchmark.py` | The 360 simulated searches with 1 to 4 drones (about 20 minutes) |
| `python scripts/prepare_area.py --area demo` | Runs all the steps below in order |
| `python scripts/download_elevation.py --area demo` | USGS elevation → `data/raw/demo/elevation.tif` |
| `python scripts/download_osm.py --area demo` | OpenStreetMap → `data/raw/demo/osm.json` |
| `python scripts/build_grid.py --area demo` | Both → `data/processed/demo/terrain.npz` (+ `.tif` for QGIS, `.png` preview) |
| `python scripts/make_placeholder_heatmap.py --area demo` | Stand-in heat map → `heatmap_placeholder.npz` |
| `python scripts/plan_lawnmower.py --area demo` | Baseline plan → `lawnmower.json`, `lawnmower_drone1.plan` |

You can also skip the config and pass a box directly:
`python scripts/download_elevation.py --bbox -105.665 40.30 -105.63 40.327 --name mytest`
(order is west, south, east, north).

## Data sources and credit

* Elevation: USGS 3D Elevation Program (public domain).
* Map features: © OpenStreetMap contributors, ODbL, via Overture Maps.
* Lost-person statistics: sources listed in `sarplanner/hikers/subjects.py`.
