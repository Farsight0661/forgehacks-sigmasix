# Likelihood-based search and rescue drone planner

ForgeHacks December 2026 · team sigmasix

When someone goes missing, drones usually fly a "lawnmower" sweep: back and
forth over the whole area, giving every spot the same attention. This project
plans a flight that checks the **most likely spots first**, keeps a safe height
over hills, and fits in one battery.

How it works:

1. **Map**: download real elevation (USGS 3DEP) and trails, roads, water,
   buildings and forest (OpenStreetMap), and combine them into one grid.
2. **Predict**: turn the grid into a heat map of where the person probably is.
3. **Plan**: fly to the hot spots first; compare against the lawnmower baseline.
4. **Fly**: export a MAVLink mission and fly it in the PX4 + Gazebo simulator.
5. **Show**: a 3D view of the terrain, heat map and path (CesiumJS).

Stretch goal: several drones splitting the heat map between them (the waypoint
format already supports it).

## Quick start

Windows step-by-step (installing Python and so on): **[docs/SETUP_WINDOWS.md](docs/SETUP_WINDOWS.md)**.

```bash
python -m venv .venv
# Windows:      .venv\Scripts\activate
# Mac / Linux:  source .venv/bin/activate
pip install -r requirements.txt

python scripts/prepare_area.py --area demo     # download + build everything for the demo area
python -m pytest                               # run the tests
```

Results land in `data/processed/demo/`. Open the `.png` files to check them.

## What's where

| Path | What it is | Owner |
|---|---|---|
| `config/areas.yaml` | Named search areas (bounding box, cell size, last known point) | everyone |
| `scripts/` | Commands you run (see below) | everyone |
| `sarplanner/formats/` | Read/write the two shared file formats. **Start here** | everyone |
| `sarplanner/data/` | Download elevation + OSM and build the terrain grid | data |
| `sarplanner/heatmap/` | Heat map. `placeholder.py` is a stand-in until the ML model is ready | ML |
| `sarplanner/planner/` | Path planners. `lawnmower.py` is the baseline; `coverage.py` scores plans | planner |
| `sarplanner/mission/` | Export waypoints to QGroundControl `.plan` / MAVLink `.waypoints` | sim |
| `sarplanner/viz.py` | Quick preview pictures | everyone |
| `sim/` | Notes for running PX4 + Gazebo (WSL2 on Windows) | sim |
| `viewer/` | CesiumJS 3D view | viewer |
| `tests/` | Automatic checks (`python -m pytest`) | everyone |
| `docs/FILE_FORMATS.md` | **The contract between parts**: grid file and waypoint list | everyone |
| `data/` | Downloads and outputs (not saved to git) | |

## Scripts

All scripts take `--area NAME` (from `config/areas.yaml`, default `demo`).
Add `--help` to any of them for options.

| Command | Does |
|---|---|
| `python scripts/prepare_area.py --area demo` | Runs all the steps below in order |
| `python scripts/download_elevation.py --area demo` | USGS elevation → `data/raw/demo/elevation.tif` |
| `python scripts/download_osm.py --area demo` | OpenStreetMap → `data/raw/demo/osm.json` |
| `python scripts/build_grid.py --area demo` | Both → `data/processed/demo/terrain.npz` (+ `.tif` for QGIS, `.png` preview) |
| `python scripts/make_placeholder_heatmap.py --area demo` | Stand-in heat map → `heatmap_placeholder.npz` |
| `python scripts/plan_lawnmower.py --area demo` | Baseline plan → `lawnmower.json`, `lawnmower_drone1.plan` |

You can also skip the config and pass a box directly:
`python scripts/download_elevation.py --bbox -105.665 40.30 -105.63 40.327 --name mytest`
(order is west, south, east, north).

## Working in parallel

Each part only needs the files from the part before it, and the demo area's
files can be made today with the scripts above. So:

* **ML / heat map**: read `terrain.npz`, write `heatmap_<name>.npz`.
* **Planner**: read `terrain.npz` + `heatmap_placeholder.npz` now (swap in the
  real heat map later), write a waypoint `.json`. Beat the lawnmower's
  `probability_covered` for the same flight time.
* **Sim / viewer**: read `lawnmower.json` / `.plan` now; the likelihood plan
  will be the same format.

## Data sources and credit

* Elevation: USGS 3D Elevation Program (public domain).
* Map features: © OpenStreetMap contributors, ODbL.
