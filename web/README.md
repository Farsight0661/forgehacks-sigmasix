# TRACE web page

The screens people see: landing page, mission planner, side-by-side and results.
Plain HTML, CSS and JavaScript. Nothing to install or build.

## Open it

From the repo root:

```bash
python scripts/serve.py
```

Then go to http://localhost:8000. This runs the trained planner behind the page.
Without it (`python -m http.server 8000 --directory web`) the page still works: a
few cases are saved plans from the trained model, and any other case comes from a
simple preview model and is labelled as a quick estimate. Double-clicking `index.html` will not work,
because browsers block pages opened that way from loading the map data.

## What's where

| File | What it does |
|---|---|
| `index.html`, `css/trace.css` | The words, layout and colours |
| `js/main.js` | Runs the screens: form, playback, labels |
| `js/scene.js` | Draws the 3D terrain, contours, likelihood, flights and drones |
| `js/model.js` | Rough stand-in planner, used when the Python server is not running |
| `js/backend.js` | Sends requests to the Python server and reads its answers |
| `js/pace.js` | Lowers the map's sharpness on slow graphics, and raises it again |
| `js/mission.js` | Makes the QGroundControl `.plan` files |
| `js/places.js` | The "Where is the search?" window: world map, coordinates and ready-made parks |
| `data/places/`, `data/world.json` | Ten more parks (`python web/tools/export_places.py`), and the world map's outlines and cities (Natural Earth, public domain) |
| `js/results.js` | Results page, from `data/benchmark.json` |
| `data/terrain.json` | Bear Lake elevation, trails and lakes. Remake with `python web/tools/export_terrain.py` |
| `data/plan.json` | One saved plan from the trained model, from `scripts/plan_search.py` |
| `data/plans/` | More saved plans from the trained model. Remake with `python web/tools/export_plans.py` |
| `data/benchmark_12h.json` | The same test with a 12-hour search. Read only when `benchmark.json` has `stay_put` |
| `data/forest.json` | Where the woods are, so replays miss people under trees. Remake with `python web/tools/export_forest.py` |
| `data/benchmark.json` | Results of the 360 simulated searches with 10,800 simulated people, from `scripts/run_benchmark.py` |

## Colours

* Neon orange `#ff5f1f`: elevation contours, the brand and the main button. Nothing else.
* Teal to white: how likely the person is to be there.
* White lines: flights. Grey ground: already searched.
* Yellow: the lost person, "found", and warnings.
