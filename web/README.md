# TRACE web page

The screens people see: landing page, mission planner, side-by-side and results.
Plain HTML, CSS and JavaScript. Nothing to install or build.

## Open it

From the repo root:

```bash
python -m http.server 8000 --directory web
```

Then go to http://localhost:8000. Double-clicking `index.html` will not work,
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
| `js/results.js` | Results page, from `data/benchmark.json` |
| `data/terrain.json` | Bear Lake elevation, trails and lakes. Remake with `python web/tools/export_terrain.py` |
| `data/benchmark.json` | Batch test numbers. **Sample numbers for now** (`"sample": true`) |

## Colours

* Neon orange `#ff5f1f`: elevation contours, the brand and the main button. Nothing else.
* Teal to white: how likely the person is to be there.
* White lines: flights. Grey ground: already searched.
* Yellow: the lost person, "found", and warnings.
