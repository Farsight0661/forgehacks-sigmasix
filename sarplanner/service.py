"""Answers "where should the drone go?" for the front end. See docs/API.md."""

from __future__ import annotations

import math

import numpy as np

from .config import DATA_DIR, REPO_ROOT, load_area
from .formats import load_grid
from .formats.grid import Grid
from .heatmap.features import TerrainFeatures
from .heatmap.model import LikelihoodModel
from .hikers.subjects import SUBJECTS
from .planner.baselines import expanding_square_points, fly_pattern, lawnmower_points
from .planner.belief import Belief, Forecast, chance_found
from .planner.flight import Airspace, DroneSpec, Looks, Sortie, merge_looks, to_mission
from .planner.likelihood import ShiftedPlanners, plan_mission

LIMITS = {"hours_missing": (0.5, 24.0), "battery_min": (10.0, 60.0), "horizon_min": (10.0, 360.0), "drones": (1, 6)}


class BadRequest(ValueError):
    """The request can't be planned; the message says why, in plain words."""


def _number(req, key, default):
    lo, hi = LIMITS[key]
    try:
        v = float(req.get(key, default))
    except (TypeError, ValueError):
        raise BadRequest(f"{key} must be a number") from None
    if not (math.isfinite(v) and lo <= v <= hi):
        raise BadRequest(f"{key} must be between {lo:g} and {hi:g}")
    return v


class PlanService:
    def __init__(self):
        self.model = LikelihoodModel.load()
        self.areas: dict[str, tuple[Grid, TerrainFeatures]] = {}

    def area(self, name: str):
        if name not in self.areas:
            if not isinstance(name, str) or not name.isidentifier():
                raise BadRequest("unknown area")
            built = DATA_DIR / "processed" / name / "terrain.npz"
            shipped = REPO_ROOT / "models" / f"terrain_{name}.npz"
            park = DATA_DIR / "simulations" / "terrain" / name / "terrain.npz"
            path = next((p for p in (built, shipped, park) if p.exists()), None)
            if path is None:
                raise BadRequest(f"no terrain for area {name!r}; run: python scripts/prepare_parks.py --area {name}")
            g = load_grid(path)
            self.areas[name] = (g, TerrainFeatures(g))
        return self.areas[name]

    @staticmethod
    def _cell(g: Grid, point, what: str) -> tuple[int, int]:
        try:
            lat, lon = float(point["lat"]), float(point["lon"])
        except (TypeError, KeyError, ValueError):
            raise BadRequest(f"{what} needs lat and lon") from None
        if not (math.isfinite(lat) and math.isfinite(lon) and abs(lat) <= 90 and abs(lon) <= 180):
            raise BadRequest(f"{what} is not a real place")
        r, c = g.lonlat_to_cell(lon, lat)
        if not (0 <= r < g.rows and 0 <= c < g.cols):
            raise BadRequest(f"{what} is outside the search area")
        return int(r), int(c)

    def plan(self, req: dict) -> dict:
        if not isinstance(req, dict):
            raise BadRequest("the request must be a JSON object")
        name = req.get("area", "demo")
        g, feats = self.area(name)
        subject = req.get("subject", "hiker")
        if subject not in SUBJECTS:
            raise BadRequest(f"subject must be one of: {', '.join(SUBJECTS)}")
        hours, battery = _number(req, "hours_missing", 3), _number(req, "battery_min", 25)
        horizon, drones = _number(req, "horizon_min", 180), int(_number(req, "drones", 1))
        start = self._cell(g, req.get("last_seen"), "last_seen")
        moved = feats.walk.lake[start] == 1
        if moved:  # a pin dropped in a lake means the shore
            land = np.argwhere(feats.walk.lake == 0)
            start = tuple(int(v) for v in land[((land - start) ** 2).sum(1).argmin()])
        home = self._cell(g, req["home"], "home") if req.get("home") else self._default_home(g, start)
        air = Airspace(g, DroneSpec(battery_min=battery))
        seen, home = (tuple(int(v) for v in air.cells(x)) for x in (start, home))

        heat = self.model.predict(feats, start, subject, hours)
        forecast = self.model.forecast(feats, feats.from_start(start), subject, hours, horizon).on(air)
        already = self._already(air, req.get("searched"))
        walks_on, stays_put = Belief(air, forecast), Belief(air, Forecast([hours], forecast.maps[:1]))
        if already:
            walks_on.look(already.count), stays_put.look(already.count)
        shown = walks_on.total() / walks_on.total().sum()

        smart, maps = plan_mission(air, forecast, home, horizon, drones, already=already, planner=ShiftedPlanners(air, home))
        mower = fly_pattern(air, lawnmower_points(air, home, drones), home, horizon)
        square = fly_pattern(air, expanding_square_points(air, seen, drones), home, horizon)
        if not smart:
            raise BadRequest("the battery is too small to fly a search from this launch point")
        minutes = list(range(int(horizon) + 1))

        def mission(sorties, label):
            if not sorties:
                return None
            curve, once = chance_found(air, sorties, walks_on, minutes)
            still, still_once = chance_found(air, sorties, stays_put, minutes)
            out = to_mission(air, sorties, home, label, {"probability_covered": round(float(curve[-1]), 4)}).to_dict()
            for key, c in (("", curve), ("_one_chance", once), ("_stay_put", still), ("_stay_put_one_chance", still_once)):
                out["found_by_minute" + key] = [round(float(v), 4) for v in c]
            return out

        lat_lon = [g.cell_center_lonlat(r, c) for r, c in ((-0.5, -0.5), (-0.5, g.cols - 0.5), (g.rows - 0.5, g.cols - 0.5), (g.rows - 0.5, -0.5))]
        frame = {
            "rows": g.rows, "cols": g.cols, "cell_size_m": g.cell_size_m,
            "corners": {k: [round(float(lo), 6), round(float(la), 6)] for k, (lo, la) in zip(("nw", "ne", "se", "sw"), lat_lon)},
        }
        return {
            "request": {**req, "area": name, "subject": subject, "hours_missing": hours, "battery_min": battery, "horizon_min": horizon, "drones": drones},
            "minutes": minutes,
            "heatmap": {**frame, "values": _values(air.gather(shown)), "chance_inside_area": heat.extra["chance_inside_area"]},
            "updates": [_small(g, minute, air.gather(m)) for minute, m in maps],
            "smart": mission(smart, "likelihood"),
            "lawnmower": mission(mower, "lawnmower"),
            "expanding_square": mission(square, "expanding_square"),
        }

    @staticmethod
    def _default_home(g: Grid, start) -> tuple[int, int]:
        """The road nearest the last-seen point: where a team can drive to."""
        road = np.argwhere(g["road"] == 1)
        if not len(road):
            return start
        r, c = road[((road - start) ** 2).sum(1).argmin()]
        return int(r), int(c)

    def _already(self, air: Airspace, searched) -> Looks | None:
        """Ground already covered: a list of paths, each a list of {lat, lon}."""
        if not searched:
            return None
        if not isinstance(searched, list) or len(searched) > 100:
            raise BadRequest("searched must be a list of up to 100 paths")
        sorties = []
        for i, path in enumerate(searched):
            if not isinstance(path, list) or len(path) > 5000:
                raise BadRequest("each searched path must be a list of points")
            cells = [self._cell(air.terrain, pt, "a searched point") for pt in path]
            if len(cells) > 1:
                track = air.fly(np.array(cells, dtype="float64"))
                # Looks skips the first and last row (take-off and landing).
                sorties.append(Sortie(1, i * 1e5, np.vstack([track[:1], track, track[-1:]])))
        return merge_looks(air, sorties) if sorties else None


def _values(p: np.ndarray) -> list[float]:
    """Row by row from the north-west corner, short numbers to keep files small."""
    return [float(f"{v:.3g}") for v in p.ravel()]


def _small(g: Grid, minute: float, p: np.ndarray, step: int = 3) -> dict:
    """An updated heat map at a third of the detail: one value per 3 x 3 cells
    (their total). The same corners, except for a sliver on the last row/column."""
    rows, cols = -(-g.rows // step), -(-g.cols // step)
    full = np.zeros((rows * step, cols * step))
    full[: g.rows, : g.cols] = p
    small = full.reshape(rows, step, cols, step).sum((1, 3))
    return {"minute": round(minute, 1), "rows": rows, "cols": cols, "cells_per_value": step, "values": _values(small)}


def demo_request() -> dict:
    a = load_area("demo")
    return {
        "area": "demo", "last_seen": {"lat": a.last_known_point[1], "lon": a.last_known_point[0]},
        "home": {"lat": a.home[1], "lon": a.home[0]}, "subject": "hiker", "hours_missing": 3, "drones": 1, "battery_min": 25,
    }
