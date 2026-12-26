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

We planned **360 simulated searches** in three parks the model had never learned from,
and scored each on 30 simulated people (10,800 in all). Every method had the same
drones, batteries, camera and launch point. The drone settings come from a real drone,
the [Freefly Astro with a thermal camera](docs/DRONE.md). People keep walking during the
search until they would have stopped. Share of people found within 3 hours:

| Drones | **TRACE** | Expanding square from the last-seen point | Lawnmower sweep of the whole 8 km area | TRACE against the square |
|---|---|---|---|---|
| 1 | **15 to 28%** | 13 to 16% | 3 to 4% | 1.16 to 1.74 times |
| 2 | **19 to 36%** | 17 to 21% | 6 to 9% | 1.13 to 1.70 times |
| 3 | **21 to 41%** | 19 to 25% | 9 to 12% | 1.12 to 1.63 times |
| 4 | **22 to 45%** | 20 to 29% | 12 to 16% | 1.12 to 1.58 times |

**Why a range?** Nobody has measured whether flying over the same trees again gives a
fresh chance of spotting someone. The low number says it doesn't (one chance per place),
the high number says it does. The truth is in between. Always quote both ends.

**The low end is not a safe lead.** It depends on how we think lost people walk. With
people who follow our first, flawed walking rules, one drone running TRACE finds slightly
*fewer* people than the square at the low end (0.97 times, range 0.94 to 1.00; 0.94 if
people also stay put), and 1.42 times as many at the high end.

The square is a standard pattern and the fairer comparison, because it also starts where
the person was last seen.

More detail on the one-drone result:

* The 95% ranges for the lead are 1.12 to 1.21 at the low end and 1.66 to 1.84 at the high end.
* One park, Bear Lake, prompted a design change after we saw plans for it, so it is not
  fully unseen. The other two together give 1.20 to 1.84 times.
* The same planner with a simple "distance from last seen" map finds 13 to 22%. The
  trained model adds 20 to 25% more people than that.
* If people stay put instead of walking on, TRACE finds 16 to 29% and the square 14 to 17%.
* About 15% of the people had already left the search area, so nobody could find them.

**After 12 hours** the drones find more people, but TRACE's lead shrinks. The slower
methods catch up when they have longer to search:

| Drones, 12 hours | **TRACE** | Expanding square | Lawnmower | TRACE against the square (95% ranges) |
|---|---|---|---|---|
| 1 | **21 to 44%** | 19 to 28% | 5 to 9% | 1.10 (1.07 to 1.12) to 1.57 (1.53 to 1.62) times |
| 4 | **27 to 61%** | 25 to 49% | 23 to 37% | 1.07 (1.05 to 1.08) to 1.26 (1.24 to 1.28) times |

* It assumes the crew and the weather last 12 hours, with up to 31 charged batteries for
  each drone.
* With people who follow our first walking rules there is no lead at the low end: 0.97
  times with one drone (0.95 to 1.00) and 0.99 with four (0.98 to 1.01). At the high end
  it is 1.37 and 1.18 times.
* TRACE's map moves on as time passes. That made almost no difference:
  [docs/TIME.md](docs/TIME.md).

**On a bad day and a good day** (one drone, 3 hours; the settings are in
[docs/DRONE.md](docs/DRONE.md)):

| | TRACE | Expanding square | TRACE against the square |
|---|---|---|---|
| Bad day: slower, shorter battery, poor spotting | 5 to 9% | 4 to 6% | 1.26 to 1.60 times |
| Good day: faster, longer battery, good spotting | 29 to 41% | 25 to 28% | 1.18 to 1.48 times |

As a predictor, the model needs to search 1.7% of the map to reach half of the
people still in the area. Distance alone needs 4.1% and our first hand-written
rules needed 7.5%.

What this does **not** show:

* **The lost people are simulated.** Their walking is tuned to published
  statistics from real searches (`results/hiker_check.json` compares them), but
  the model learned from the same kind of simulation it was tested on. No real
  search has been tested.
* Our simulated hikers end up on trails, roads or streams more often than real
  ones did (55% against 42%). That probably helps TRACE.
* **The chances of spotting someone are borrowed or judged**, not measured on
  people with this camera: 78% in the open comes from a deer survey, and 25% under
  trees is our judgement. See [docs/DRONE.md](docs/DRONE.md).
* TRACE moves its map on as time passes. That matches how people behave, but it
  did not find more people: no difference for people who walk on, and 2 to 3% fewer
  for people who stay put. See [docs/TIME.md](docs/TIME.md).
* Avoiding steep ground is partly our choice; see `results/README.md`.
* The heat map can be too tightly packed around the last-seen point after the
  first few hours, including at the Bear Lake demo spot.
* Collisions between drones and take-off spacing are not modelled.
* Next to cliffs the drone can be up to about 350 m above the ground below it.
  US rules normally cap drones at about 120 m, so a real flight there needs
  permission or a lower, slower route.
* We have not flown a TRACE mission on a real Astro. Our files do not load on DJI drones.

The launch point barely mattered when we tested it with our first drone settings, on the
training parks: up to 12 roadside spots, moving between batteries, and carrying the drone
in on foot all gave no gain. So TRACE launches from the nearest road.

Every simulated search and person is in [data/simulations](data/simulations/README.md).
Earlier results, and why they were replaced, are in `results/`.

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
| `data/simulations/` | Every simulated search and person behind the results, and the park maps | |
| `data/raw/`, `data/processed/` | Downloads and outputs (not saved to git) | |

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
| `python scripts/run_benchmark.py` | The 360 simulated searches with 1 to 4 drones (about an hour; about three for every run in `data/simulations/`) |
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
* Tree cover: © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium, CC BY 4.0.
* Lost-person statistics: sources listed in `sarplanner/hikers/subjects.py`.
