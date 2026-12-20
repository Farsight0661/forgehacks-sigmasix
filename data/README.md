# data/

Nothing in here is saved to git; the scripts fill it in.

* `raw/<area>/` holds what we downloaded: `elevation.tif` (USGS) and `osm.json` (OpenStreetMap).
* `processed/<area>/` holds what we made: `terrain.npz`, heat maps, waypoint lists, mission files and preview pictures.

Delete a folder and run `python scripts/prepare_area.py --area <name>` to rebuild it.
