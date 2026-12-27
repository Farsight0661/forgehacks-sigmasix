"""Checks for searching somewhere other than Bear Lake (sarplanner/places.py)."""

import base64
import json

import numpy as np
import pytest

from sarplanner import places
from sarplanner.config import REPO_ROOT
from sarplanner.data.overture import RELEASE, SOURCES
from sarplanner.formats import load_grid
from sarplanner.hikers.simulate import lake_mask
from sarplanner.places import PlaceError, copernicus_tiles, make_place, place_id, start_points

PARKS = json.loads((REPO_ROOT / "web/data/places/index.json").read_text())


def test_names_and_tiles():
    assert place_id(-33.9628, 18.4098) == "at_s0339628_e0184098" and place_id(1, -2).isidentifier()
    assert copernicus_tiles((-0.1, -0.1, 0.1, 0.1)) == [
        f"Copernicus_DSM_COG_10_{a}_00_{b}_00_DEM" for a in ("S01", "N00") for b in ("W001", "E000")]


@pytest.mark.parametrize("lat, lon", [(80, 0), (0, 180), (float("nan"), 0)])
def test_impossible_places_are_refused(lat, lon, tmp_path):
    with pytest.raises(PlaceError, match="latitude"):
        make_place(lat, lon, tmp_path)


def test_failed_download_leaves_nothing_behind(tmp_path, monkeypatch):
    def broken(*_):
        raise OSError("no internet")

    monkeypatch.setattr(places, "download_heights", broken)
    with pytest.raises(OSError):
        make_place(40, -105, tmp_path)
    assert not list(tmp_path.iterdir())


def test_file_list_matches_the_release():
    listed = json.loads((REPO_ROOT / "config/overture_files.json").read_text())
    assert listed["release"] == RELEASE and set(listed["files"]) == set(SOURCES)
    for theme in SOURCES:
        assert 1 <= len(places._overture_files(theme, (7.7, 45.9, 7.8, 46.0))) < 10


@pytest.mark.parametrize("park", PARKS, ids=[p["id"] for p in PARKS])
def test_ready_made_parks(park):
    """The page's map and saved plan belong to the planner's own terrain."""
    page = json.loads((REPO_ROOT / f"web/data/places/{park['id']}.json").read_text(encoding="utf-8"))
    plan = json.loads((REPO_ROOT / f"web/data/places/{park['id']}_plan.json").read_text())
    grid = load_grid(REPO_ROOT / f"data/simulations/terrain/{park['id']}/terrain.npz")
    heights = np.frombuffer(base64.b64decode(page["elevation_dm_b64"]), "<u2")
    assert len(heights) == page["rows"] * page["cols"]
    assert abs(heights.mean() / 10 + page["elevation_base_m"] - grid["elevation_m"].mean()) < 5
    heat = plan["heatmap"]
    assert (heat["rows"], heat["cols"]) == grid.shape == (page["forest"]["rows"], page["forest"]["cols"])
    for corner, at in heat["corners"].items():
        assert page["forest"]["corners"][corner] == pytest.approx(at, abs=1e-5)
    lake = np.unpackbits(np.frombuffer(base64.b64decode(page["forest"]["lake_bits_b64"]), "u1"))[: grid.rows * grid.cols].reshape(grid.shape)
    assert (lake == lake_mask(grid["water"])).all() and not lake[start_points(grid)[0]]
    assert plan["request"]["area"] == park["id"] and plan["request"] | park["request"] == plan["request"]
    seen, home = start_points(grid)
    for cell, key in ((seen, "last_seen"), (home, "home")):
        lon, lat = grid.cell_center_lonlat(*cell)
        assert (park["request"][key]["lon"], park["request"][key]["lat"]) == pytest.approx((lon, lat), abs=1e-6)
