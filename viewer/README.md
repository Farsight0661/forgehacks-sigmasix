# 3D viewer (CesiumJS)

Goal: a web page showing the real terrain in 3D, the heat map draped on it,
and the planned path(s) flying over it; lawnmower vs likelihood side by side.

## Inputs (see docs/FILE_FORMATS.md)

* `data/processed/<area>/lawnmower.json` and the likelihood plan `.json`:
  lat/lon/`alt_amsl_m` per waypoint, ready for a Cesium polyline.
* `heatmap_*.npz`: the viewer can't read `.npz` directly. Plan: add a small
  Python export script that writes the heat map as a coloured PNG plus its
  lat/lon corners, and drape it with `SingleTileImageryProvider`.

## Notes

* Cesium World Terrain needs a free Cesium ion access token
  (https://ion.cesium.com). Keep the token out of git.
* `alt_amsl_m` is above mean sea level; Cesium wants height above the
  ellipsoid. The difference (the geoid height) is about −15 m around Colorado.
  For the demo, either add a fixed offset or sample terrain with
  `sampleTerrainMostDetailed` and add `alt_agl_m`.
* Serve the page locally with `python -m http.server` from the repo root.

## To do (viewer owner)

- [ ] Static page that loads one waypoint `.json` and draws it over terrain.
- [ ] Heat map overlay.
- [ ] Animate a drone marker along the path; two plans side by side.
