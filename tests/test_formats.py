import numpy as np
import pytest

from sarplanner.formats import (
    KIND_HEATMAP,
    DroneRoute,
    Grid,
    GridFormatError,
    Home,
    Mission,
    Waypoint,
    WaypointFormatError,
    load_grid,
    load_mission,
    save_grid,
    save_mission,
)


def make_grid(kind="terrain"):
    elev = np.arange(12, dtype="float32").reshape(3, 4)
    layers = {"elevation_m": elev}
    if kind == KIND_HEATMAP:
        layers = {"probability": np.full((3, 4), 1 / 12, dtype="float32")}
    return Grid(layers=layers, crs="EPSG:32613", origin_x=1000.0, origin_y=5000.0,
                cell_size_m=30.0, kind=kind, area_name="t", bbox_lonlat=[-105, 40, -104.9, 40.1])


def test_grid_round_trip(tmp_path):
    g = make_grid()
    loaded = load_grid(save_grid(g, tmp_path / "g.npz"))
    assert loaded.same_grid_as(g)
    np.testing.assert_array_equal(loaded["elevation_m"], g["elevation_m"])
    assert loaded.area_name == "t"


def test_cell_coordinates():
    g = make_grid()
    x, y = g.cell_center_xy(0, 0)
    assert (x, y) == (1015.0, 4985.0)  # row 0 is the north edge
    assert tuple(int(v) for v in g.xy_to_cell(1015.0, 4985.0)) == (0, 0)
    assert tuple(int(v) for v in g.xy_to_cell(1000 + 3.5 * 30, 5000 - 2.5 * 30)) == (2, 3)


def test_heatmap_must_sum_to_one(tmp_path):
    hm = make_grid(KIND_HEATMAP)
    save_grid(hm, tmp_path / "ok.npz")
    hm.layers["probability"] = hm.layers["probability"] * 2
    with pytest.raises(GridFormatError):
        save_grid(hm, tmp_path / "bad.npz")


def test_layers_must_match_shape():
    g = make_grid()
    g.layers["slope_deg"] = np.zeros((2, 2))
    with pytest.raises(GridFormatError):
        save_grid(g, "unused.npz")


def make_mission():
    wps = [Waypoint(lat=40.0, lon=-105.0, alt_amsl_m=2100, alt_agl_m=100),
           Waypoint(lat=40.001, lon=-105.0, alt_amsl_m=2110, alt_agl_m=100)]
    return Mission(area_name="t", planner="test", home=Home(40.0, -105.0, 2000),
                   drones=[DroneRoute(1, wps)])


def test_mission_round_trip(tmp_path):
    m = make_mission()
    loaded = load_mission(save_mission(m, tmp_path / "m.json"))
    assert loaded.drones[0].waypoints == m.drones[0].waypoints
    assert loaded.home == m.home


def test_mission_rejects_underground_waypoint(tmp_path):
    m = make_mission()
    m.drones[0].waypoints[0].alt_agl_m = -5
    with pytest.raises(WaypointFormatError):
        save_mission(m, tmp_path / "m.json")
