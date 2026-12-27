# Shared file formats

The project is split into parts that different people build at the same time.
They only talk to each other through **two kinds of file**. If your code reads
and writes these files correctly, it will plug into everyone else's.

```
 data scripts ──► terrain.npz ──► heat map model ──► heatmap.npz ──► planner ──► waypoints.json ──► mission export (.plan) ──► PX4 sim
                       │                                  │                           │
                       └──────────────────────────────────┴───────────────────────────┴──► 3D viewer (CesiumJS)
```

Always use the helper functions in `sarplanner/formats/`. They check the rules
below for you, so a broken file fails loudly where it was made instead of
confusingly later.

---

## 1. Grid file (`.npz`): terrain grids and heat maps

A grid is a map cut into equal squares (**cells**), like graph paper laid
over the ground. Each cell holds numbers: its height, its slope, whether a
trail crosses it, how likely the missing person is to be there, and so on.
Each kind of number is a **layer**.

### How it is stored

A NumPy `.npz` file (a zip of arrays):

* one 2D array per layer, all the same shape `(rows, cols)`,
* one entry called `_meta` holding a JSON string that says where the grid is.

### Reading and writing

```python
from sarplanner.formats import load_grid, save_grid

terrain = load_grid("data/processed/demo/terrain.npz")
terrain["elevation_m"]          # 2D numpy array, metres above sea level
terrain.shape                    # (rows, cols)
terrain.cell_size_m              # e.g. 30.0
lon, lat = terrain.cell_center_lonlat(row=10, col=20)
row, col = terrain.lonlat_to_cell(-105.64, 40.31)
```

Plain NumPy also works (`np.load(path)`), but you skip the checks.

### Where the grid sits (`_meta`)

```json
{
  "format": "sar-grid",
  "version": 1,
  "kind": "terrain",
  "area_name": "demo",
  "crs": "EPSG:32613",
  "origin_x": 443490.0,
  "origin_y": 4464240.0,
  "cell_size_m": 30.0,
  "rows": 101,
  "cols": 101,
  "bbox_lonlat": [-105.665, 40.3, -105.63, 40.327],
  "layers": {"elevation_m": {"units": "m", "description": "..."}},
  "created_utc": "2026-12-20T23:00:00+00:00",
  "extra": {}
}
```

| Field | Meaning |
|---|---|
| `kind` | `"terrain"` or `"heatmap"` |
| `crs` | The map projection, always a UTM zone so that x/y are **metres** |
| `origin_x`, `origin_y` | Map coordinates of the **top-left corner** of the grid |
| `cell_size_m` | Width of one square cell, in metres |
| `rows`, `cols` | Grid size |
| `bbox_lonlat` | The area that was asked for: `[west, south, east, north]` |

**Orientation rule:** row 0 is the **north** edge and column 0 is the **west**
edge (the same way you look at a map or an image). The centre of cell
`(row, col)` is at:

```
x = origin_x + (col + 0.5) * cell_size_m
y = origin_y - (row + 0.5) * cell_size_m
```

### Terrain grid layers (`terrain.npz`, `kind = "terrain"`)

| Layer | Type | Meaning |
|---|---|---|
| `elevation_m` | float32 | Ground height above sea level, metres |
| `slope_deg` | float32 | Steepness, 0 = flat, 45 = very steep |
| `trail` | 0/1 | A hiking trail or footpath crosses the cell |
| `road` | 0/1 | A road crosses the cell |
| `water` | 0/1 | River, stream or lake |
| `building` | 0/1 | A building |
| `forest` | 0/1 | Woods or forest |
| `dist_trail_m` | float32 | Metres to the nearest trail (capped at 5000) |
| `dist_road_m` | float32 | Metres to the nearest road (capped at 5000) |
| `dist_water_m` | float32 | Metres to the nearest water (capped at 5000) |

New layers can be added any time; code should ignore layers it does not know.

### Heat map (`heatmap*.npz`, `kind = "heatmap"`)

* **Must** be on exactly the same cells as the terrain grid it came from
  (same `crs`, `origin_x`, `origin_y`, `cell_size_m`, `rows`, `cols`). Make it
  with `terrain.new_like({...}, kind="heatmap")` and this is automatic.
* **Must** have a layer called `probability`:
  * float32, no NaN, nothing negative,
  * all cells add up to **1.0** (it is "the chance the person is in this cell").
* May have other layers (for example `uncertainty`).

```python
from sarplanner.formats import load_grid, save_grid, KIND_HEATMAP

terrain = load_grid("data/processed/demo/terrain.npz")
p = my_model(terrain)            # 2D array, any positive scores
p = p / p.sum()                  # make it add up to 1
heatmap = terrain.new_like({"probability": p.astype("float32")}, kind=KIND_HEATMAP)
save_grid(heatmap, "data/processed/demo/heatmap_model.npz")
```

---

## 2. Waypoint list (`.json`): a planned flight

A list of points (latitude, longitude, height) that a drone flies to in
order. It holds a list of drones so the swarm stretch goal works without a
format change; with one drone, the list has one entry.

### Example

```json
{
  "format": "sar-waypoints",
  "version": 1,
  "created_utc": "2026-12-20T23:00:00+00:00",
  "area_name": "demo",
  "planner": "lawnmower",
  "cruise_speed_mps": 10.0,
  "home": {"lat": 40.3105, "lon": -105.644, "alt_amsl_m": 2900.4},
  "drones": [
    {
      "drone_id": 1,
      "waypoints": [
        {"lat": 40.32694, "lon": -105.66483, "alt_amsl_m": 3172.6, "alt_agl_m": 118.3, "hold_s": 0.0},
        {"lat": 40.32697, "lon": -105.66307, "alt_amsl_m": 3160.2, "alt_agl_m": 104.9, "hold_s": 0.0}
      ]
    }
  ],
  "stats": {"distance_m": 68900.0, "flight_time_s": 6890.0, "probability_covered": 1.0}
}
```

### Fields

| Field | Meaning |
|---|---|
| `planner` | Which planner made it: `"lawnmower"`, `"likelihood"`, ... |
| `cruise_speed_mps` | Flying speed in metres per second |
| `home` | Take-off and landing spot. `alt_amsl_m` is the ground height there |
| `drones[].drone_id` | 1, 2, 3, ... unique within the file |
| `waypoints[].lat`, `lon` | Degrees, WGS84 (the normal GPS kind) |
| `waypoints[].alt_amsl_m` | Height above **mean sea level**, metres |
| `waypoints[].alt_agl_m` | Height above the **ground** right under the point (must be ≥ 0) |
| `waypoints[].hold_s` | Seconds to stay there (0 = fly through). At home with `alt_agl_m` 0 it is a battery swap on the ground |
| `waypoints[].t_s` | Optional. Arrival time in seconds after launch, battery swaps included |
| `waypoints[].sortie` | Optional. Which battery this point belongs to: 1, 2, 3, ... |
| `stats` | Anything the planner wants to report. Use these names when you can: `distance_m`, `flight_time_s`, `probability_covered` (0 to 1), `swath_m`, `agl_m` |

Rules:

* The drone takes off from `home`, flies the waypoints in order, and returns
  home. Do not repeat home as the first or last waypoint. (Plans that use
  several batteries do start and end each one above home, so the climb is clear.)
* The planner is responsible for clearing the terrain **between** waypoints,
  not just at them. Keep waypoints close enough together (about 150 m or less
  in hilly ground).

### Reading and writing

```python
from sarplanner.formats import Mission, DroneRoute, Home, Waypoint, save_mission, load_mission

m = load_mission("data/processed/demo/lawnmower.json")
for wp in m.drones[0].waypoints:
    print(wp.lat, wp.lon, wp.alt_amsl_m)
```

### Turning it into a drone mission

```python
from sarplanner.mission.export import export_mission
export_mission(m, "data/processed/demo", "lawnmower")
# writes lawnmower_drone1.plan (QGroundControl) and lawnmower_drone1.waypoints
# a plan with several batteries gives one file each: lawnmower_drone1_battery1.plan, ...
```

The exporter converts heights to "metres above home" (MAVLink frame 3,
`GLOBAL_RELATIVE_ALT`), adds a take-off at the start and Return To Launch at
the end.

---

## Changing a format

Talk to the team first. Then bump `FORMAT_VERSION` in the matching file in
`sarplanner/formats/`, update this page, and update the tests in
`tests/test_formats.py`. Adding a new optional layer or stat does **not** need a
version bump.
