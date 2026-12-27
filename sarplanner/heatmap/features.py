"""Turn a terrain grid plus "who, where, how long ago" into model inputs.

Every map cell becomes one row of numbers. The most useful one is
``travel_h``: how many hours a fit adult would need to walk there from the
last-seen point, given the slopes, trails and lakes in between.
"""

from __future__ import annotations

import heapq

import numba as nb
import numpy as np

from ..formats.grid import Grid
from ..hikers.simulate import DC, DR, WalkMap
from ..hikers.subjects import SUBJECTS, get_subject

FEATURES = [
    "distance_km",
    "travel_h",
    "reach_ratio",  # travel_h compared with the time they have had
    "detour",  # travel time compared with a straight flat walk
    "climb_m",  # height compared with the last-seen point
    "hours_missing",
    "is_child",
    "is_elderly",
    "slope_deg",
    "on_path",
    "dist_path_m",
    "dist_road_m",
    "dist_water_m",
    "dist_building_m",
    "drainage",
    "relief_m",  # height compared with the land around it: + ridge, - valley
    "start_dist_path_m",
    "start_slope_deg",
]


@nb.njit(cache=True)
def _travel_time(elev, path, lake, cell, r0, c0):
    """Walking hours from (r0, c0) to every cell (Dijkstra's algorithm)."""
    rows, cols = elev.shape
    t = np.full((rows, cols), np.inf)
    t[r0, c0] = 0.0
    heap = [(0.0, r0 * cols + c0)]
    while heap:
        cur, k = heapq.heappop(heap)
        r, c = k // cols, k % cols
        if cur > t[r, c]:
            continue
        for d in range(8):
            rr, cc = r + DR[d], c + DC[d]
            if rr < 0 or cc < 0 or rr >= rows or cc >= cols or lake[rr, cc]:
                continue
            dist = cell * (1.41421 if d % 2 else 1.0)
            grade = abs((elev[rr, cc] - elev[r, c]) / dist + 0.05)
            kmh = 6.0 * np.exp(-3.5 * grade)
            if not path[rr, cc]:
                kmh *= 0.7
            new = cur + dist / 1000.0 / max(kmh, 0.15)
            if new < t[rr, cc]:
                t[rr, cc] = new
                heapq.heappush(heap, (new, rr * cols + cc))
    return t


class TerrainFeatures:
    """The inputs that depend only on the land. Make one per area and reuse it."""

    def __init__(self, terrain: Grid):
        from scipy import ndimage

        from ..data.build_grid import distance_to

        self.terrain = terrain
        self.walk = WalkMap.from_terrain(terrain)
        cell = terrain.cell_size_m
        elev = self.walk.elev
        self.static = {
            "slope_deg": terrain["slope_deg"],
            "on_path": self.walk.path,
            "dist_path_m": np.minimum(terrain["dist_trail_m"], terrain["dist_road_m"]),
            "dist_road_m": terrain["dist_road_m"],
            "dist_water_m": terrain["dist_water_m"],
            "dist_building_m": distance_to(terrain["building"], cell),
            "drainage": self.walk.drainage,
            "relief_m": elev - ndimage.uniform_filter(elev, size=2 * int(300 / cell) + 1),
        }
        rows, cols = np.indices(terrain.shape)
        self._rows, self._cols = rows, cols

    def from_start(self, start_cell) -> dict[str, np.ndarray]:
        """Inputs that depend on the last-seen point."""
        r0, c0 = int(start_cell[0]), int(start_cell[1])
        w = self.walk
        dist_km = np.hypot(self._rows - r0, self._cols - c0) * w.cell_m / 1000
        travel = np.minimum(_travel_time(w.elev, w.path, w.lake, w.cell_m, r0, c0), 99.0)
        return {
            "distance_km": dist_km,
            "travel_h": travel,
            "detour": travel / (dist_km / 5.0 + 0.02),
            "climb_m": w.elev - w.elev[r0, c0],
            "start_dist_path_m": self.static["dist_path_m"][r0, c0],
            "start_slope_deg": self.static["slope_deg"][r0, c0],
        }

    def matrix(self, start: dict, subject: str, hours: float, cells=None) -> np.ndarray:
        """Rows = cells (all of them, or the flat indexes in ``cells``)."""
        subj = get_subject(subject)
        n = self._rows.size if cells is None else len(cells)
        scenario = {
            "hours_missing": hours,
            "is_child": float(subj.name == "child"),
            "is_elderly": float(subj.name == "elderly"),
            "reach_ratio": start["travel_h"] / (hours * subj.speed),
        }
        out = np.empty((n, len(FEATURES)), dtype="float32")
        for j, name in enumerate(FEATURES):
            v = scenario.get(name, start.get(name, self.static.get(name)))
            if np.ndim(v) == 0:
                out[:, j] = v
            else:
                out[:, j] = v.ravel() if cells is None else v.ravel()[cells]
        return out


assert set(SUBJECTS) == {"hiker", "child", "elderly"}, "update is_child / is_elderly when adding a subject"
