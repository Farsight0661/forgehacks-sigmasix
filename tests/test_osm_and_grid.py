import numpy as np
import rasterio
from affine import Affine

from sarplanner.data.build_grid import build_terrain_grid, utm_crs_for
from sarplanner.data.elevation import tiles_for_bbox
from sarplanner.data.osm import categorize, parse_osm
from sarplanner.heatmap.placeholder import placeholder_heatmap
from sarplanner.mission.export import to_qgc_plan, to_wpl110
from sarplanner.planner.coverage import probability_covered
from sarplanner.planner.lawnmower import plan_lawnmower

BBOX = (-105.66, 40.30, -105.64, 40.315)

# A tiny fake Overpass answer: one trail across the middle, one lake, one road.
FAKE_OSM = {"elements": [
    {"type": "way", "tags": {"highway": "path"},
     "geometry": [{"lat": 40.3075, "lon": -105.66}, {"lat": 40.3075, "lon": -105.64}]},
    {"type": "way", "tags": {"highway": "secondary"},
     "geometry": [{"lat": 40.30, "lon": -105.65}, {"lat": 40.315, "lon": -105.65}]},
    {"type": "way", "tags": {"natural": "water"},
     "geometry": [{"lat": 40.311, "lon": -105.645}, {"lat": 40.311, "lon": -105.642},
                  {"lat": 40.313, "lon": -105.642}, {"lat": 40.313, "lon": -105.645},
                  {"lat": 40.311, "lon": -105.645}]},
    {"type": "way", "tags": {"amenity": "bench"}, "geometry": [{"lat": 40.31, "lon": -105.65}]},
]}


def fake_dem(path):
    """A sloped surface in lat/lon, like the real USGS file."""
    w, s, e, n = BBOX[0] - 0.01, BBOX[1] - 0.01, BBOX[2] + 0.01, BBOX[3] + 0.01
    res = 0.0001
    cols, rows = int((e - w) / res), int((n - s) / res)
    elev = (3000 + np.linspace(0, 200, cols)[None, :] + np.zeros((rows, 1))).astype("float32")
    with rasterio.open(path, "w", driver="GTiff", height=rows, width=cols, count=1, dtype="float32",
                       crs="EPSG:4269", transform=Affine(res, 0, w, 0, -res, n), nodata=np.nan) as dst:
        dst.write(elev, 1)
    return path


def test_tiles_for_bbox():
    assert tiles_for_bbox((-105.7, 40.28, -105.62, 40.34)) == ["n41w106"]
    assert sorted(tiles_for_bbox((-105.1, 40.9, -104.9, 41.1))) == ["n41w105", "n41w106", "n42w105", "n42w106"]


def test_utm_zone():
    assert utm_crs_for(-105.6, 40.3) == "EPSG:32613"
    assert utm_crs_for(151.2, -33.9) == "EPSG:32756"


def test_categorize():
    assert categorize({"highway": "footway"}) == "trail"
    assert categorize({"highway": "residential"}) == "road"
    assert categorize({"waterway": "stream"}) == "water"
    assert categorize({"amenity": "bench"}) is None


def test_parse_osm():
    feats = parse_osm(FAKE_OSM)
    assert len(feats["trail"]) == 1 and len(feats["road"]) == 1
    assert feats["water"][0].geom_type == "Polygon"


def test_full_pipeline(tmp_path):
    dem = fake_dem(tmp_path / "elevation.tif")
    grid = build_terrain_grid(BBOX, 30, dem, parse_osm(FAKE_OSM), area_name="t")
    assert grid["trail"].sum() > 0 and grid["road"].sum() > 0 and grid["water"].sum() > 0
    assert grid["dist_trail_m"][grid["trail"] == 1].max() == 0
    assert 3000 <= grid["elevation_m"].min() and grid["elevation_m"].max() <= 3200
    assert not np.isnan(grid["elevation_m"]).any()

    hm = placeholder_heatmap(grid, (-105.65, 40.3075))
    assert np.isclose(hm["probability"].sum(), 1.0, atol=1e-4)

    m = plan_lawnmower(grid, (-105.65, 40.3075), swath_m=150, agl_m=100)
    wps = m.drones[0].waypoints
    assert all(w.alt_agl_m >= 100 for w in wps)
    assert probability_covered(hm, m.drones, 150) > 0.95

    plan = to_qgc_plan(m, m.drones[0])
    assert plan["mission"]["items"][0]["command"] == 22  # takeoff first
    assert plan["mission"]["items"][-1]["command"] == 20  # return to launch last
    assert len(plan["mission"]["items"]) == len(wps) + 2
    assert to_wpl110(m, m.drones[0]).startswith("QGC WPL 110\n")


def test_parse_multipolygon_with_hole():
    def ring(x0, y0, x1, y1):
        return [{"lat": y0, "lon": x0}, {"lat": y0, "lon": x1}, {"lat": y1, "lon": x1},
                {"lat": y1, "lon": x0}, {"lat": y0, "lon": x0}]
    data = {"elements": [{"type": "relation", "tags": {"type": "multipolygon", "natural": "wood"},
                          "members": [{"type": "way", "role": "outer", "geometry": ring(0, 0, 1, 1)},
                                      {"type": "way", "role": "inner", "geometry": ring(0.4, 0.4, 0.6, 0.6)}]}]}
    forest = parse_osm(data)["forest"]
    assert len(forest) == 1
    assert abs(forest[0].area - 0.96) < 1e-9


def test_parse_real_overpass_sample():
    """A trimmed piece of a real Overpass answer for the demo area (Dec 2026).
    Bear Lake is a multipolygon whose outline is split across two ways."""
    import json
    from pathlib import Path

    data = json.loads((Path(__file__).parent / "fixtures" / "overpass_bear_lake_sample.json").read_text())
    feats = parse_osm(data)
    assert len(feats["trail"]) == 2
    assert len(feats["road"]) == 1
    assert len(feats["water"]) == 2  # the lake and the creek
    lake = next(f for f in feats["water"] if f.geom_type in ("Polygon", "MultiPolygon"))
    assert lake.area > 0
