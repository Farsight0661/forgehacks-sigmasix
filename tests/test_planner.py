"""Checks for the simulation, the model and the planner on small made-up land."""

import json

import numpy as np
import pytest

from sarplanner.data.build_grid import distance_to, slope_degrees
from sarplanner.formats import Grid, Mission, load_grid, validate_mission
from sarplanner.heatmap.features import FEATURES, TerrainFeatures
from sarplanner.heatmap.model import MODEL_PATH, LikelihoodModel
from sarplanner.hikers.simulate import SNAPSHOT_HOURS, WalkMap, simulate
from sarplanner.hikers.subjects import SUBJECTS
from sarplanner.mission.export import export_mission
from sarplanner.planner.baselines import expanding_square_points, fly_pattern, lawnmower_points
from sarplanner.planner.flight import Airspace, DroneSpec, clearance, merge_looks, to_mission
from sarplanner.planner.likelihood import plan_mission


def make_terrain(n=100, cliff=300.0):
    r, c = np.indices((n, n))
    elev = (1000 + 2.0 * c + np.where(r > 60, cliff, 0)).astype("float32")  # a gentle slope and a cliff
    layers = {"elevation_m": elev, "slope_deg": slope_degrees(elev, 30.0)}
    for k in ("trail", "road", "water", "building", "forest"):
        layers[k] = np.zeros((n, n), "uint8")
    layers["trail"][30, :] = 1
    layers["road"][:, 5] = 1
    layers["water"][10:20, 70:85] = 1  # a lake
    layers["forest"][:, 50:] = 1
    for k in ("trail", "road", "water"):
        layers[f"dist_{k}_m"] = distance_to(layers[k], 30.0)
    return Grid(layers, "EPSG:32613", 443000.0, 4465000.0, 30.0, area_name="made_up")


@pytest.fixture(scope="module")
def terrain():
    return make_terrain()


@pytest.fixture(scope="module")
def heat(terrain):
    r, c = np.indices(terrain.shape)
    p = np.exp(-((r - 65) ** 2 + (c - 70) ** 2) / 150.0) + 0.5 * np.exp(-((r - 25) ** 2 + (c - 30) ** 2) / 80.0)
    return p / p.sum()


def test_people_stay_out_of_lakes_and_spread_with_time(terrain):
    walk = WalkMap.from_terrain(terrain)
    pos = simulate(walk, (30, 60), SUBJECTS["hiker"], 2000, seed=1)
    assert pos.shape == (2000, len(SNAPSHOT_HOURS), 2)
    spread = []
    for h in range(len(SNAPSHOT_HOURS)):
        q = pos[:, h][pos[:, h, 0] >= 0]
        assert not walk.lake[q[:, 0], q[:, 1]].any()
        d = np.hypot(q[:, 0] - 30, q[:, 1] - 60).sum() + 1e3 * (len(pos) - len(q))  # gone = far
        spread.append(d)
    assert spread == sorted(spread)
    assert np.array_equal(pos, simulate(walk, (30, 60), SUBJECTS["hiker"], 2000, seed=1))


def test_flights_respect_battery_and_terrain(terrain, heat):
    air = Airspace(terrain, DroneSpec(battery_min=15))
    home, heat = tuple(air.cells((50, 5))), air.spread(heat)
    smart, maps = plan_mission(air, heat, home, horizon_min=80)
    mower = fly_pattern(air, lawnmower_points(air, home), home, 80)
    square = fly_pattern(air, expanding_square_points(air, air.cells((50, 50))), home, 80)
    for sorties in (smart, mower, square):
        assert len(sorties) >= 3
        for s in sorties:
            assert s.track[-1, 3] <= air.spec.usable_s
            assert np.allclose(s.track[[0, -1], :2], home)
            assert (np.diff(s.track[:, 3]) >= 0).all()
        assert clearance(air, sorties)[0] >= air.spec.min_clear_m - 1
        assert sorties[-1].end_s <= 80 * 60
    for a, b in zip(smart, smart[1:]):
        assert b.start_s == pytest.approx(a.end_s + air.spec.swap_min * 60)
    for _, m in maps:
        assert m.sum() == pytest.approx(1.0)
    cover = [merge_looks(air, s).found_by(heat, [80])[0] for s in (smart, mower)]
    assert cover[0] > cover[1]


def test_found_by_matches_miss_chance(terrain, heat):
    air = Airspace(terrain)
    heat = air.spread(heat)
    sorties, _ = plan_mission(air, heat, air.cells((50, 5)), horizon_min=60)
    looks = merge_looks(air, sorties)
    assert looks.found_by(heat, [1e6])[0] == pytest.approx(1 - (heat * (1 - air.see) ** looks.count).sum())
    curve = looks.found_by(heat, range(61))
    assert curve[0] == 0 and (np.diff(curve) >= 0).all()


def test_two_drones_find_more(terrain, heat):
    air = Airspace(terrain)
    heat = air.spread(heat)
    one, two = (merge_looks(air, plan_mission(air, heat, air.cells((50, 5)), 30, drones=n)[0]).found_by(heat, [30])[0] for n in (1, 2))
    assert two > one


def test_mission_format_and_one_file_per_battery(terrain, heat, tmp_path):
    air = Airspace(terrain, DroneSpec(battery_min=15))
    sorties, _ = plan_mission(air, air.spread(heat), air.cells((50, 5)), horizon_min=50)
    m = to_mission(air, sorties, air.cells((50, 5)), "likelihood")
    validate_mission(m)
    m = Mission.from_dict(json.loads(json.dumps(m.to_dict())))
    w = m.drones[0].waypoints
    assert all(a.t_s <= b.t_s for a, b in zip(w, w[1:]))
    swaps = [x for x in w if x.hold_s > 0]
    assert len(swaps) == len(sorties) - 1
    assert all(x.hold_s == pytest.approx(300, abs=1) and x.alt_agl_m == 0 for x in swaps)
    files = export_mission(m, tmp_path, "likelihood")
    assert len([f for f in files if f.suffix == ".plan"]) == len(sorties)


@pytest.mark.skipif(not MODEL_PATH.exists(), reason="no trained model")
def test_model_gives_a_valid_heat_map(terrain):
    model, feats = LikelihoodModel.load(), TerrainFeatures(terrain)
    assert feats.matrix(feats.from_start((30, 60)), "child", 2.0).shape == (terrain.rows * terrain.cols, len(FEATURES))
    p = model.predict(feats, (30, 60), "hiker", 1.0)["probability"]
    assert p[feats.walk.lake == 1].sum() == 0


@pytest.mark.skipif(not MODEL_PATH.exists(), reason="no trained model")
def test_heat_map_spreads_as_time_passes():
    model, feats = LikelihoodModel.load(), TerrainFeatures(load_grid(MODEL_PATH.parent / "terrain_demo.npz"))
    r, c = np.indices(feats.terrain.shape)
    d = np.hypot(r - 138, c - 150)
    far = [(model.predict(feats, (138, 150), "elderly", h)["probability"] * d).sum() for h in (0.5, 1.0, 3.0)]
    assert far == sorted(far)


def test_crop_keeps_positions(terrain):
    part = terrain.crop(20, 30, 40, 50)
    assert part.shape == (40, 50)
    assert np.allclose(part.cell_center_xy(0, 0), terrain.cell_center_xy(20, 30))
    assert part["elevation_m"][3, 4] == terrain["elevation_m"][23, 34]


def test_shipped_demo_terrain_loads():
    g = load_grid(MODEL_PATH.parent / "terrain_demo.npz")
    assert g.area_name == "demo" and g["trail"].sum() > 1000


def test_launch_spots_are_on_the_road_and_cost_time(terrain, heat):
    from sarplanner.planner.launch import MODES, LaunchSites, plan_pattern, plan_smart

    air, feats = Airspace(terrain), TerrainFeatures(terrain)
    sites = LaunchSites(terrain, (50, 60), feats.from_start((50, 60))["travel_h"])
    assert all(terrain["road"][r, c] == 1 for r, c in sites.cells)
    # 25 km/h along the road, straight up and down column 5
    metres = abs(sites.cells[1][0] - sites.cells[0][0]) * 30
    assert sites.drive_s[0, 1] == pytest.approx(metres / (25 / 3.6))
    sites, heat = sites.on(air), air.spread(heat)
    points = expanding_square_points(air, sites.last_seen, 2)
    for mode in MODES:
        for flights in (plan_smart(air, heat, sites, 60, 2, mode), plan_pattern(air, points, sites, 60, mode)):
            assert flights and max(s.end_s for s in flights) <= 3600
            for d in (1, 2):
                mine = [s for s in flights if s.drone == d]
                assert all(b.start_s >= a.end_s + air.spec.swap_min * 60 - 1 for a, b in zip(mine, mine[1:]))


def test_camera_strip_is_as_wide_as_the_drone_says(terrain):
    from sarplanner.planner.flight import SPECS, Looks, Sortie

    for spec in SPECS.values():
        air = Airspace(terrain, spec)
        row = int(air.cells(50))
        looks = Looks(air, [Sortie(1, 0.0, air.sortie(np.array([[row, 20.0], [row, 120.0]]), (row, 20)))])
        assert (looks.count[:, 70] > 0).sum() * air.cell == spec.swath_m
    p = np.random.default_rng(0).random(terrain.shape)
    air = Airspace(terrain)
    assert air.split == 2 and air.cell == 15 and np.allclose(air.gather(air.spread(p)), p)
    with pytest.raises(ValueError, match="does not fit"):
        Airspace(terrain, DroneSpec(swath_m=77))


def _bench():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import run_benchmark

    return run_benchmark


def _looks(air, events):
    """Looks made up by hand: (small cell, seconds) pairs."""
    from sarplanner.planner.flight import Looks

    looks = Looks(air)
    looks.cell, looks.when = np.array([e[0] for e in events]), np.array([float(e[1]) for e in events])
    return looks


def test_people_under_trees_can_have_one_chance_only(terrain):
    found = _bench().found_minutes
    air = Airspace(terrain)  # trees from column 50 (small cell 100) on
    grass, trees = 60 * 200 + 20, 60 * 200 + 150
    looks = _looks(air, [(c, t) for c in (grass, trees) for t in (60, 600, 1200)])
    places = np.array([[grass], [grass], [trees], [trees], [-1]])
    luck = np.array([0.9, 0.1, 0.9, 0.7, 0.9])  # found on look 1, 2, 1, 2
    assert found(looks, places, luck).tolist() == [1, 10, 1, 10, np.inf]
    assert found(looks, places, luck, one_chance=True).tolist() == [1, 10, 1, np.inf, np.inf]


def test_walking_people_are_only_found_where_they_are(terrain):
    found = _bench().found_minutes
    air = Airspace(terrain)
    a, b = 60 * 200 + 150, 60 * 200 + 154  # two map cells, both under trees
    walks = np.repeat([[a, b]], 3, axis=0).repeat(20, axis=1)  # in a for 10 minutes, then in b
    luck = np.array([0.9, 0.7, 0.9])
    # Walked into ground that was searched before: found there by the next pass.
    assert found(_looks(air, [(b, 60), (b, 900)]), walks, luck)[0] == 15
    # Left before the drone came: not found.
    assert found(_looks(air, [(a, 900)]), walks, luck)[0] == np.inf
    # Missed under one tree, walked on: gets a new chance under the next, even in the strict view.
    assert found(_looks(air, [(a, 60), (a, 300), (b, 900)]), walks, luck, one_chance=True)[1] == 15
    # Looking twice at the same place does not help in the strict view.
    assert found(_looks(air, [(a, 60), (a, 300)]), walks, luck, one_chance=True)[1] == np.inf
    # One pass over a person stepping into the next cell is one look, not two.
    assert found(_looks(air, [(a, 599), (b, 605)]), walks, luck)[1] == np.inf


def test_every_look_counts(terrain):
    """Twenty passes over the same spot are twenty looks, not eight."""
    from sarplanner.planner.flight import Looks, Sortie

    air = Airspace(terrain, DroneSpec(battery_min=60))
    there_and_back = np.array([[100.0, 20.0], [100.0, 90.0]] * 10)
    s = Sortie(1, 0.0, air.sortie(there_and_back, (100, 20)))
    looks = Looks(air, [s, Sortie(2, 5000.0, s.track)])
    one = Looks(air, [s])
    mid = one.count[100, 55]
    assert mid > 8 and looks.count[100, 55] == 2 * mid == (looks.cell == 100 * looks.count.shape[1] + 55).sum()
    t = looks.time_of(100, 55, np.arange(2 * mid + 1))
    assert (np.diff(t[:-1]) > 60).all() and t[-1] == np.inf
    p = np.zeros(looks.count.shape)
    p[100, 55] = 1
    assert looks.found_by(p, [1e6])[0] == pytest.approx(1 - (1 - air.see[100, 55]) ** (2 * mid))


def test_repeat_passes_under_trees_count_for_less(terrain, heat):
    from dataclasses import replace

    from sarplanner.planner.belief import Belief, Forecast

    for w in (0.0, 0.5, 1.0):
        air = Airspace(terrain, replace(DroneSpec(), fresh_trees=w))
        p = air.spread(heat)
        b = Belief(air, Forecast([1.0], [p]))
        assert np.allclose(b.worth(), p * air.see)
        for _ in range(3):  # what a look finds is what is gone from the map
            was, worth = b.total(), b.worth()
            b.look(np.ones(p.shape, dtype=int))
            assert np.allclose(was - b.total(), worth)
        b = Belief(air, Forecast([1.0], [p]))
        b.look(np.ones(p.shape, dtype=int))
        assert np.allclose(b.worth()[:, 100:], p[:, 100:] * w * 0.25 * 0.75)  # trees
        assert np.allclose(b.worth()[:, :100], p[:, :100] * 0.78 * 0.22)  # open ground


def test_belief_follows_time(terrain, heat):
    from sarplanner.planner.belief import Belief, Forecast

    air = Airspace(terrain)
    first, later = heat, np.roll(heat, 15, axis=1) * 0.8  # they drift east, and a fifth leave
    f = Forecast([2.0, 3.0], [first, later]).on(air)
    b = Belief(air, f)
    b.wait(60)
    for part in (b.fresh, b.new + b.missed, b.total()):  # nobody searched: the model's own later map
        assert np.allclose(part, air.spread(later))
    # Searched woods: whoever walks in afterwards counts as not looked at yet.
    b = Belief(air, f)
    b.look(np.ones(b.now.shape, dtype=int))
    assert b.new[:, 100:].sum() == 0
    b.wait(60)
    rises = f.at(60) > f.at(0)
    trees = air.terrain["forest"] == 1
    assert (b.new[rises & trees] > 0).all() and b.new[~rises & trees].sum() == 0
    assert b.fresh.sum() < 0.8 * 0.8  # nothing comes back from outside
    # A total that rises does not create people.
    b = Belief(air, Forecast([2.0, 3.0], [later, first]).on(air))
    b.wait(60)
    assert b.fresh.sum() == pytest.approx(1.0)


def test_chance_found_matches_simulated_people(terrain, heat):
    """The curve shown on the page agrees with dice rolled for people who stay put."""
    from sarplanner.planner.belief import Belief, Forecast, chance_found

    air = Airspace(terrain)
    f = Forecast([1.0], [air.spread(heat)])
    sorties, _ = plan_mission(air, f, air.cells((50, 5)), horizon_min=60)
    curves = chance_found(air, sorties, Belief(air, f), range(61))
    looks = merge_looks(air, sorties)
    for one_chance, c in zip((False, True), curves):
        assert np.allclose(c, looks.found_by(f.maps[0], range(61), one_chance))
    rng = np.random.default_rng(3)
    places = rng.choice(f.maps[0].size, size=4000, p=f.maps[0].ravel())[:, None]
    for one_chance, c in zip((False, True), curves):
        share = (_bench().found_minutes(looks, places, rng.random(4000), one_chance) <= 60).mean()
        assert share == pytest.approx(c[-1], abs=0.03)
