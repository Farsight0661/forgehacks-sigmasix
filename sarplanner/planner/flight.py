"""How the drone flies and what its camera sees. Every planner uses this file,
so comparisons between planners are fair: same speed, battery, camera, terrain
clearance and battery swap time.

The defaults describe one real drone and camera: a Freefly Astro carrying the
Wiris Pro thermal camera. Every source, and every number that is still our own
assumption, is listed in docs/DRONE.md. ``SPECS`` holds the other set-ups we test.
"""

from __future__ import annotations

from dataclasses import dataclass

import numba as nb
import numpy as np

from ..formats.grid import Grid
from ..formats.waypoints import DroneRoute, Home, Mission, Waypoint


@dataclass(frozen=True)
class DroneSpec:
    cruise_mps: float = 10.0  # Astro's default speed on a mission
    climb_mps: float = 4.0  # Astro on a mission
    descend_mps: float = 3.0  # Astro on a mission
    accel_mps2: float = 3.5  # how hard it brakes and speeds up around corners
    battery_min: float = 25.0  # maker: 25 to 30 minutes with this camera
    reserve: float = 0.2  # share of the battery never planned for
    swap_min: float = 5.0  # time on the ground to change battery
    swath_m: float = 75.0  # the camera sees 83 m from 100 m up; 10% is overlap
    agl_m: float = 100.0  # target height above the ground right below
    min_clear_m: float = 60.0  # never closer than this to any ground nearby
    leg_m: float = 150.0  # longest gap between waypoints
    see_open: float = 0.78  # chance one pass spots a person in the open
    see_forest: float = 0.25  # chance one pass spots a person under trees
    # Does another pass under trees get a fresh chance, or do the same branches hide
    # the person again? Nobody has measured it. 1 = fresh chance, 0 = one chance only.
    # TRACE plans with equal belief in both.
    fresh_trees: float = 0.5

    @property
    def usable_s(self) -> float:
        return self.battery_min * 60 * (1 - self.reserve)


# The same drone on a bad day and on a good day, and the numbers we guessed before
# looking up real drones (they reproduce results/benchmark_v2.json).
SPECS = {
    "astro": DroneSpec(),
    "cautious": DroneSpec(cruise_mps=5.0, battery_min=20.0, reserve=0.3, see_open=0.49, see_forest=0.10),
    "optimistic": DroneSpec(cruise_mps=15.0, battery_min=30.0, see_open=0.92, see_forest=0.50),
    "first_guess": DroneSpec(swath_m=150.0, see_open=0.85, see_forest=0.50, fresh_trees=1.0),
}


@nb.njit(cache=True)
def turn_time(dr1, dc1, dr2, dc2, cruise, accel):
    """Seconds lost slowing down for a corner: none if straight, 2 s for a right
    angle, about 3 s for a U-turn (with the default speed)."""
    a, b = np.hypot(dr1, dc1), np.hypot(dr2, dc2)
    if a < 1e-9 or b < 1e-9:
        return 0.0
    cos = min(max((dr1 * dr2 + dc1 * dc2) / (a * b), -1.0), 1.0)
    return cruise / accel * np.sqrt((1.0 - cos) / 2.0)


@nb.njit(cache=True)
def _fly(rc, elev, high, cell, cruise, climb, descend, accel, agl, clear, leg):
    """Fly straight lines through ``rc`` (row, col). Adds waypoints so legs are
    short, picks safe heights, and returns rows of (row, col, height, seconds)."""
    rows, cols = elev.shape
    pts = [(rc[0, 0], rc[0, 1])]
    for i in range(1, len(rc)):
        dr, dc = rc[i, 0] - rc[i - 1, 0], rc[i, 1] - rc[i - 1, 1]
        n = max(int(np.ceil(np.hypot(dr, dc) * cell / leg - 1e-6)), 1)
        for k in range(1, n + 1):
            pts.append((rc[i - 1, 0] + dr * k / n, rc[i - 1, 1] + dc * k / n))
    m = len(pts)
    out = np.empty((m, 4))
    for i in range(m):
        r, c = pts[i]
        out[i, 0], out[i, 1] = r, c
        out[i, 2] = high[min(max(int(round(r)), 0), rows - 1), min(max(int(round(c)), 0), cols - 1)] + agl
    # Ground can poke up between waypoints: raise both ends until it is cleared.
    for _ in range(6):
        ok = True
        for i in range(1, m):
            d = np.hypot(out[i, 0] - out[i - 1, 0], out[i, 1] - out[i - 1, 1])
            n = max(int(d * 2), 1)
            need = 0.0
            for k in range(n + 1):
                f = k / n
                r = min(max(int(round(out[i - 1, 0] * (1 - f) + out[i, 0] * f)), 0), rows - 1)
                c = min(max(int(round(out[i - 1, 1] * (1 - f) + out[i, 1] * f)), 0), cols - 1)
                need = max(need, elev[r, c] + clear - (out[i - 1, 2] * (1 - f) + out[i, 2] * f))
            if need > 0:
                out[i - 1, 2] += need
                out[i, 2] += need
                ok = False
        if ok:
            break
    out[0, 3] = 0.0
    for i in range(1, m):
        flat = np.hypot(out[i, 0] - out[i - 1, 0], out[i, 1] - out[i - 1, 1]) * cell
        dz = out[i, 2] - out[i - 1, 2]
        out[i, 3] = out[i - 1, 3] + max(flat / cruise, dz / climb, -dz / descend)
        if i > 1:
            out[i, 3] += turn_time(
                out[i - 1, 0] - out[i - 2, 0], out[i - 1, 1] - out[i - 2, 1],
                out[i, 0] - out[i - 1, 0], out[i, 1] - out[i - 1, 1], cruise, accel,
            )
    return out


@nb.njit(cache=True)
def _look(track, shape, t0, radius, every_s=60.0):
    """Every look the camera gets along ``track``: (cell index, time) pairs in time
    order, and how many looks each cell got. A cell gets a new look when at least a
    minute has gone by since it was last in view."""
    rows, cols = shape
    count = np.zeros((rows, cols), dtype=np.int64)
    last = np.full((rows, cols), -1e9)
    cell, when, n_ev = np.empty(1 << 16, dtype=np.int64), np.empty(1 << 16), 0
    reach = int(np.ceil(radius))
    for i in range(1, len(track)):
        a, b = track[i - 1], track[i]
        n = max(int(np.ceil(np.hypot(b[0] - a[0], b[1] - a[1]))), 1)
        for k in range(1, n + 1):
            f = k / n
            r, c = a[0] * (1 - f) + b[0] * f, a[1] * (1 - f) + b[1] * f
            t = t0 + a[3] * (1 - f) + b[3] * f
            ri, ci = int(round(r)), int(round(c))
            for rr in range(max(ri - reach, 0), min(ri + reach + 1, rows)):
                for cc in range(max(ci - reach, 0), min(ci + reach + 1, cols)):
                    if (rr - r) ** 2 + (cc - c) ** 2 > radius * radius:
                        continue
                    if t - last[rr, cc] > every_s:
                        if n_ev == len(cell):  # full: double the room
                            cell, when = np.append(cell, cell), np.append(when, when)
                        cell[n_ev], when[n_ev] = rr * cols + cc, t
                        n_ev += 1
                        count[rr, cc] += 1
                    last[rr, cc] = t
    return cell[:n_ev].copy(), when[:n_ev].copy(), count


def _split(swath_m: float, cell_m: float) -> int:
    for k in range(1, 7):
        n = swath_m * k / cell_m
        if abs(n - round(n)) < 1e-6 and round(n) % 2 == 1:
            return k
    raise ValueError(f"a {swath_m:g} m strip does not fit {cell_m:g} m cells; try a multiple of 5 m")


class Airspace:
    """One area prepared for flying: safe heights and how visible people are.

    The camera strip must be a whole, odd number of cells wide, or flights along
    cell centres would see more ground than they should. So each map cell is split
    into ``split`` x ``split`` smaller ones when needed. Everything that flies uses
    the small cells: convert with ``cells`` (positions) and ``spread`` (heat maps).
    """

    def __init__(self, terrain: Grid, spec: DroneSpec = DroneSpec()):
        from scipy import ndimage

        self.split = _split(spec.swath_m, terrain.cell_size_m)
        terrain = terrain.refine(self.split, ("elevation_m", "forest"))
        self.terrain, self.spec = terrain, spec
        self.elev = terrain["elevation_m"].astype("float64")
        self.cell = float(terrain.cell_size_m)
        k = 2 * max(int(round(spec.leg_m / 2 / self.cell)), 1) + 1
        # Height reference: fly agl_m above it. In flat ground it is the ground
        # below; next to a cliff it rises so the cliff top is cleared too.
        near = ndimage.maximum_filter(self.elev, size=k)
        self.high = np.maximum(self.elev, near - (spec.agl_m - spec.min_clear_m))
        self.see = np.where(terrain["forest"] == 1, spec.see_forest, spec.see_open)

        # How much each cell trusts that another pass is a fresh chance.
        self.fresh = np.where(terrain["forest"] == 1, spec.fresh_trees, 1.0)

    def unseen(self, count) -> np.ndarray:
        """Chance that someone is still not spotted after ``count`` looks at each cell."""
        return self.fresh * (1 - self.see) ** count + (1 - self.fresh) * (1 - self.see * (count > 0))

    def next_look(self, count) -> np.ndarray:
        """Chance that someone is spotted by one more look, after ``count`` looks."""
        return self.see * (self.fresh * (1 - self.see) ** count + (1 - self.fresh) * (count == 0))

    def cells(self, rc, part=0):
        """Map cells to small cells. ``part`` picks which one inside the map cell."""
        return np.asarray(rc) * self.split + part

    def spread(self, p: np.ndarray) -> np.ndarray:
        """A heat map on the small cells, with the same total."""
        return np.repeat(np.repeat(p, self.split, 0), self.split, 1) / self.split**2

    def gather(self, p: np.ndarray) -> np.ndarray:
        """Back from small cells to map cells, with the same total."""
        k = self.split
        return p.reshape(p.shape[0] // k, k, p.shape[1] // k, k).sum((1, 3))

    def fly(self, rc) -> np.ndarray:
        s = self.spec
        return _fly(np.asarray(rc, dtype="float64"), self.elev, self.high, self.cell, s.cruise_mps, s.climb_mps, s.descend_mps, s.accel_mps2, s.agl_m, s.min_clear_m, s.leg_m)

    def sortie(self, rc, home) -> np.ndarray:
        """Take off at home, fly ``rc``, land at home. Includes the climb and landing."""
        track = self.fly(np.vstack([[home], rc, [home]]))
        ground = self.elev[int(home[0]), int(home[1])]
        up, down = track[0, 2] - ground, track[-1, 2] - ground
        first, last = track[0].copy(), track[-1].copy()
        track[:, 3] += up / self.spec.climb_mps
        first[2], first[3] = ground, 0.0
        last[2], last[3] = ground, track[-1, 3] + down / self.spec.descend_mps
        return np.vstack([first, track, last])


@dataclass
class Sortie:
    drone: int
    start_s: float  # take-off time after launch of the mission
    track: np.ndarray  # rows of (row, col, height above sea level, seconds since take-off)

    @property
    def end_s(self) -> float:
        return self.start_s + float(self.track[-1, 3])


class Looks:
    """When the camera saw each cell, with no limit on how many times.

    ``cell`` and ``when`` list every look (cell = row * columns + column), sorted by
    cell and then time. ``count[r, c]`` is how many looks a cell got.
    """

    def __init__(self, air: Airspace, sorties: list[Sortie] = ()):
        self.air = air
        self.count = np.zeros(air.terrain.shape, dtype="int64")
        cells, whens = [np.empty(0, "int64")], [np.empty(0)]
        for s in sorties:
            # Skip the vertical climb and landing.
            c, t, n = _look(s.track[1:-1], air.terrain.shape, s.start_s, air.spec.swath_m / 2 / air.cell)
            cells.append(c), whens.append(t)
            self.count += n
        self.cell, self.when = np.concatenate(cells), np.concatenate(whens)
        order = np.lexsort((self.when, self.cell))
        self.cell, self.when = self.cell[order], self.when[order]
        self._from = np.concatenate([[0], np.cumsum(self.count.ravel())])  # where each cell's looks start

    def time_of(self, r, c, k) -> np.ndarray:
        """Time of each cell's k-th look, counting from 0. Infinite if there was none."""
        i, k = np.asarray(r) * self.count.shape[1] + np.asarray(c), np.asarray(k)
        ok = k < self.count.ravel()[i]
        out = np.full(np.shape(ok), np.inf)
        out[ok] = self.when[(self._from[i] + k)[ok]]
        return out

    def found_by(self, p: np.ndarray, minutes, one_chance: bool = False, before: np.ndarray | None = None) -> np.ndarray:
        """Chance of having found the person by each minute, if ``p`` is right.
        ``one_chance``: under trees, only the first pass can spot them (docs/DRONE.md).
        ``before``: looks each cell had in an earlier search that found nobody."""
        if before is not None:
            trees = self.air.terrain["forest"] == 1
            left = (1 - self.air.see) ** (np.where(trees, np.minimum(before, 1), before) if one_chance else before)
            p = p * left / (p * left).sum()
        see = self.air.see.ravel()[self.cell]
        k = np.arange(len(self.cell)) - self._from[self.cell]  # looks this cell had before
        gain = p.ravel()[self.cell] * see * (1 - see) ** k
        if one_chance:
            if before is not None:
                k = k + before.ravel()[self.cell]
            gain[(self.air.terrain["forest"].ravel()[self.cell] == 1) & (k > 0)] = 0
        order = np.argsort(self.when, kind="stable")
        total = np.concatenate([[0.0], np.cumsum(gain[order])])
        return total[np.searchsorted(self.when[order], np.asarray(minutes) * 60.0, side="right")]


def merge_looks(air: Airspace, sorties: list[Sortie]) -> Looks:
    """Looks from several sorties, in time order (drones fly at the same time)."""
    return Looks(air, sorties)


def clearance(air: Airspace, sorties: list[Sortie]) -> tuple[float, float]:
    """(lowest, highest) height above the ground anywhere along the flights."""
    lo, hi = np.inf, 0.0
    for s in sorties:
        t = s.track[1:-1]
        for a, b in zip(t[:-1], t[1:]):
            f = np.linspace(0, 1, 11)
            r = np.clip(np.round(a[0] + (b[0] - a[0]) * f).astype(int), 0, air.elev.shape[0] - 1)
            c = np.clip(np.round(a[1] + (b[1] - a[1]) * f).astype(int), 0, air.elev.shape[1] - 1)
            h = a[2] + (b[2] - a[2]) * f - air.elev[r, c]
            lo, hi = min(lo, h.min()), max(hi, h.max())
    return float(lo), float(hi)


def to_mission(air: Airspace, sorties: list[Sortie], home_cell, planner: str, stats: dict | None = None) -> Mission:
    """The shared waypoint format (docs/FILE_FORMATS.md)."""
    g, spec = air.terrain, air.spec
    lon, lat = g.cell_center_lonlat(home_cell[0], home_cell[1])
    ground = float(air.elev[int(home_cell[0]), int(home_cell[1])])
    drones, dist = [], 0.0
    for d in sorted({s.drone for s in sorties}):
        wps: list[Waypoint] = []
        mine = [s for s in sorties if s.drone == d]
        for i, s in enumerate(mine):
            t = s.track[1:-1]
            lons, lats = g.cell_center_lonlat(t[:, 0], t[:, 1])
            agl = t[:, 2] - air.elev[np.clip(np.round(t[:, 0]).astype(int), 0, g.rows - 1), np.clip(np.round(t[:, 1]).astype(int), 0, g.cols - 1)]
            dist += float(np.hypot(np.hypot(np.diff(s.track[:, 0]), np.diff(s.track[:, 1])) * air.cell, np.diff(s.track[:, 2])).sum())
            for la, lo, z, h, sec in zip(lats, lons, t[:, 2], agl, t[:, 3]):
                wps.append(Waypoint(round(float(la), 6), round(float(lo), 6), round(float(z), 1), round(float(h), 1), 0.0, round(s.start_s + float(sec), 1), i + 1))
            if i < len(mine) - 1:  # land, change battery, take off again
                wps.append(Waypoint(round(float(lat), 6), round(float(lon), 6), round(ground, 1), 0.0, round(mine[i + 1].start_s - s.end_s, 1), round(s.end_s, 1), i + 1))
        drones.append(DroneRoute(d, wps))
    lo, hi = clearance(air, sorties)
    return Mission(
        area_name=g.area_name, planner=planner, home=Home(round(float(lat), 6), round(float(lon), 6), round(ground, 1)),
        drones=drones, cruise_speed_mps=spec.cruise_mps,
        stats={
            "distance_m": round(dist, 1), "flight_time_s": round(sum(float(s.track[-1, 3]) for s in sorties), 1),
            "mission_time_s": round(max(s.end_s for s in sorties), 1), "batteries": len(sorties),
            "swath_m": spec.swath_m, "agl_m": spec.agl_m, "min_clearance_m": round(lo, 1), "max_height_above_ground_m": round(hi, 1),
            **(stats or {}),
        },
    )
