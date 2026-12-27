# data/

`simulations/` holds the data behind our results, with [its own guide](simulations/README.md).
The other two folders are not saved to git; the scripts fill them in.

* `raw/<area>/` holds what we downloaded: `elevation.tif` (USGS) and the trails, roads, water and buildings (OpenStreetMap).
* `processed/<area>/` holds what we made: `terrain.npz`, heat maps, waypoint lists, mission files and preview pictures.

Delete a folder and run `python scripts/prepare_area.py --area <name>` to rebuild it.
