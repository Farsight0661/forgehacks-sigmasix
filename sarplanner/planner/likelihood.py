"""The likelihood-first planner.

For each battery it searches over thousands of possible routes and keeps the
one that sees the most probability, with a bonus for seeing it early. Every
route has to get home with the battery reserve untouched. After each battery
the heat map is updated ("we looked there and saw nothing", and the person may
have walked on) and the next battery is planned on the updated map. With several drones, each new flight is
planned around the ones already in the air, so they spread out on their own.

The search is a *beam search*: the map becomes a lattice of points one camera
width apart, all routes grow one step at a time, and only the most promising
few hundred survive each lattice step of flight.
"""

from __future__ import annotations

import heapq

import numba as nb
import numpy as np

from ..hikers.simulate import DC, DR
from .belief import Belief, Forecast
from .flight import Airspace, Looks, Sortie, turn_time


@nb.njit(cache=True)
def _leg_time(dz, flat, cruise, climb, descend):
    return max(flat / cruise, dz / climb, -dz / descend)


@nb.njit(cache=True)
def _times(alt, step_m, src, cruise, climb, descend, to_src):
    """Fastest flying time between ``src`` and every lattice point, and the
    neighbour to go through. ``to_src``: time towards it instead of away."""
    rows, cols = alt.shape
    t = np.full(rows * cols, np.inf)
    via = np.full(rows * cols, -1, dtype=np.int64)
    t[src] = 0.0
    heap = [(0.0, src)]
    while heap:
        cur, k = heapq.heappop(heap)
        if cur > t[k]:
            continue
        r, c = k // cols, k % cols
        for d in range(8):
            rr, cc = r + DR[d], c + DC[d]
            if rr < 0 or cc < 0 or rr >= rows or cc >= cols:
                continue
            dz = alt[rr, cc] - alt[r, c]
            if to_src:
                dz = -dz
            new = cur + _leg_time(dz, step_m * (1.41421 if d % 2 else 1.0), cruise, climb, descend)
            j = rr * cols + cc
            if new < t[j]:
                t[j], via[j] = new, k
                heapq.heappush(heap, (new, j))
    return t, via


@nb.njit(cache=True)
def _beam(value, alt, step_m, cruise, climb, descend, accel, home, t_out, via_out, t_back, budget, starts, pull, width, bucket_s, early):
    """Returns the best route as lattice indexes, starting and ending at home."""
    rows, cols = alt.shape
    size = rows * cols
    nb_max = int(budget / bucket_s) + 2
    cap = nb_max * width + len(starts) + 1
    node = np.empty(cap, dtype=np.int64)
    parent = np.full(cap, -1, dtype=np.int64)
    came_r = np.zeros(cap)  # direction of the last step, to charge for corners
    came_c = np.zeros(cap)
    time = np.empty(cap)
    got = np.empty(cap)
    seen = np.zeros((cap, size), dtype=np.bool_)
    n_kept = 0
    # Waiting routes per time bucket: (parent, node, time, got).
    slots = width * 24
    q_parent = np.empty((nb_max, slots), dtype=np.int64)
    q_node = np.empty((nb_max, slots), dtype=np.int64)
    q_time = np.empty((nb_max, slots))
    q_got = np.empty((nb_max, slots))
    q_n = np.zeros(nb_max, dtype=np.int64)

    # First states: home itself, and a direct flight to each promising spot.
    for s in starts:
        if t_out[s] + t_back[s] > budget:
            continue
        i = n_kept
        k = s
        g = 0.0
        while True:
            if not seen[i, k]:
                seen[i, k] = True
                g += value[k] * (1.0 - early * t_out[k] / budget)
            if k == home:
                break
            k = via_out[k]
        node[i], time[i], got[i] = s, t_out[s], g
        if s != home:
            came_r[i] = s // cols - via_out[s] // cols
            came_c[i] = s % cols - via_out[s] % cols
        n_kept += 1
        b = int(time[i] / bucket_s)
        if q_n[b] < slots:
            j = q_n[b]
            q_parent[b, j], q_node[b, j], q_time[b, j], q_got[b, j] = -(i + 1), s, time[i], g
            q_n[b] += 1

    best, best_i = -1.0, 0
    for b in range(nb_max):
        m = q_n[b]
        if m == 0:
            continue
        rank = np.empty(m)
        for j in range(m):
            rank[j] = -(q_got[b, j] + pull[q_node[b, j]])
        order = np.argsort(rank)
        kept_here = 0
        here = np.empty(width, dtype=np.int64)
        for j in order:
            if kept_here >= width:
                break
            k = q_node[b, j]
            same = False
            for x in here[:kept_here]:
                if node[x] == k and abs(got[x] - q_got[b, j]) < 1e-9:
                    same = True
                    break
            if same:
                continue
            p = q_parent[b, j]
            if p < 0:
                i = -p - 1  # a first state, already stored
            else:
                i = n_kept
                if i >= cap:
                    break
                n_kept += 1
                node[i], parent[i], time[i], got[i] = k, p, q_time[b, j], q_got[b, j]
                came_r[i], came_c[i] = k // cols - node[p] // cols, k % cols - node[p] % cols
                seen[i] = seen[p]
                seen[i, k] = True
            here[kept_here] = i
            kept_here += 1
            if got[i] > best:
                best, best_i = got[i], i
            r, c = k // cols, k % cols
            for d in range(8):
                rr, cc = r + DR[d], c + DC[d]
                if rr < 0 or cc < 0 or rr >= rows or cc >= cols:
                    continue
                q = rr * cols + cc
                t = time[i] + _leg_time(alt[rr, cc] - alt[r, c], step_m * (1.41421 if d % 2 else 1.0), cruise, climb, descend)
                t += turn_time(came_r[i], came_c[i], DR[d], DC[d], cruise, accel)
                if t + t_back[q] > budget:
                    continue
                g = got[i]
                if not seen[i, q]:
                    g += value[q] * (1.0 - early * t / budget)
                bb = min(int(t / bucket_s), nb_max - 1)
                if bb <= b:
                    bb = b + 1
                if bb < nb_max and q_n[bb] < slots:
                    x = q_n[bb]
                    q_parent[bb, x], q_node[bb, x], q_time[bb, x], q_got[bb, x] = i, q, t, g
                    q_n[bb] += 1

    path = []
    i = best_i
    while parent[i] >= 0:
        path.append(node[i])
        i = parent[i]
    k = node[i]
    while True:
        path.append(k)
        if k == home:
            break
        k = via_out[k]
    return np.array(path[::-1]), best


class LikelihoodPlanner:
    """Plans one battery at a time. Reuse one object for all batteries."""

    def __init__(self, air: Airspace, home_cell, width: int = 120, early: float = 0.35, pull: float = 1.0, shift=(0, 0)):
        self.air, self.home = air, (float(home_cell[0]), float(home_cell[1]))
        self.width, self.early, self.pull = width, early, pull
        rows, cols = air.terrain.shape
        k = max(int(round(air.spec.swath_m / air.cell)), 1)
        # Slide the lattice so that home sits on a lattice point, plus ``shift``.
        self.k = k
        anchor = int(self.home[0]) + shift[0], int(self.home[1]) + shift[1]
        self.off = (anchor[0] - k // 2) % k - k, (anchor[1] - k // 2) % k - k
        self.r = np.arange(self.off[0] + k // 2, rows, k)
        self.c = np.arange(self.off[1] + k // 2, cols, k)
        self.r, self.c = self.r[self.r >= 0], self.c[self.c >= 0]
        self.alt = air.high[np.ix_(self.r, self.c)] + air.spec.agl_m
        near_r, near_c = np.abs(self.r - self.home[0]).argmin(), np.abs(self.c - self.home[1]).argmin()
        self.home_i = int(near_r * len(self.c) + near_c)
        s = air.spec
        step = k * air.cell
        self.step_m = step
        speeds = (s.cruise_mps, s.climb_mps, s.descend_mps)
        self.t_out, self.via_out = _times(self.alt, step, self.home_i, *speeds, False)
        self.t_back, self.via_back = _times(self.alt, step, self.home_i, *speeds, True)

    def _blocks(self, p: np.ndarray) -> np.ndarray:
        """Total of ``p`` in the camera footprint around each lattice point."""
        half = self.k // 2
        s = np.pad(np.cumsum(np.cumsum(p, 0), 1), ((1, 0), (1, 0)))
        r0, r1 = np.clip(self.r - half, 0, p.shape[0]), np.clip(self.r + half + 1, 0, p.shape[0])
        c0, c1 = np.clip(self.c - half, 0, p.shape[1]), np.clip(self.c + half + 1, 0, p.shape[1])
        return s[np.ix_(r1, c1)] - s[np.ix_(r0, c1)] - s[np.ix_(r1, c0)] + s[np.ix_(r0, c0)]

    def plan(self, worth: np.ndarray, spare_s: float = 0.0) -> np.ndarray:
        """Best route for one battery, as (row, col) points between take-off and
        landing. ``worth`` = chance that a look at each cell now spots the person."""
        from scipy import ndimage

        s = self.air.spec
        value = self._blocks(worth)
        ground = self.air.elev[int(self.home[0]), int(self.home[1])]
        rise = self.alt.ravel()[self.home_i] - ground
        gap = np.hypot(self.r[self.home_i // len(self.c)] - self.home[0], self.c[self.home_i % len(self.c)] - self.home[1]) * self.air.cell
        budget = s.usable_s - spare_s - 2 * gap / s.cruise_mps - rise / s.climb_mps - rise / s.descend_mps
        # Promising spots to fly straight to: the richest neighbourhoods.
        rich = ndimage.gaussian_filter(value, 1.5, mode="constant")
        peak = (rich == ndimage.maximum_filter(rich, size=5)) & (rich > 0)
        idx = np.nonzero(peak.ravel())[0]
        idx = idx[np.argsort(-rich.ravel()[idx])][:25]
        starts = np.unique(np.concatenate([[self.home_i], idx]))
        # A route next to rich unseen ground is worth a little more than its score.
        pull = self.pull * ndimage.gaussian_filter(value, 2.0, mode="constant").ravel()
        path, _ = _beam(
            value.ravel(), self.alt, self.step_m, s.cruise_mps, s.climb_mps, s.descend_mps, s.accel_mps2, self.home_i,
            self.t_out, self.via_out, self.t_back, budget, starts, pull, self.width, self.step_m / s.cruise_mps, self.early,
        )
        back = [int(path[-1])]
        while back[-1] != self.home_i:
            back.append(int(self.via_back[back[-1]]))
        path = np.concatenate([path, back[1:]]).astype(int)
        cells = np.column_stack([self.r[path // len(self.c)], self.c[path % len(self.c)]]).astype("float64")
        return _straighten(cells)


def _straighten(cells: np.ndarray) -> np.ndarray:
    """Drop repeated points and points in the middle of a straight line."""
    keep = [cells[0]]
    for i in range(1, len(cells) - 1):
        a, b = cells[i] - cells[i - 1], cells[i + 1] - cells[i]
        if not np.array_equal(a, b):
            keep.append(cells[i])
    keep.append(cells[-1])
    return np.array(keep)


class ShiftedPlanners:
    """The planner on one or more lattices, each shifted by a few cells. Each battery
    uses whichever finds the most. In our tests more than one barely helped."""

    def __init__(self, air: Airspace, home_cell, shifts=((0, 0),), **settings):
        self.air, self.home = air, (float(home_cell[0]), float(home_cell[1]))
        self.planners = [LikelihoodPlanner(air, home_cell, shift=x, **settings) for x in shifts]

    def fly(self, worth: np.ndarray, drone: int, start_s: float) -> tuple[Sortie, Looks] | None:
        """The best flight for one battery and what it sees. ``worth`` as in ``plan``."""
        spec = self.air.spec
        best, best_score = None, 0.0
        for planner in self.planners:
            # The exact flight can be a few seconds longer than the lattice
            # says. If it touches the battery reserve, plan again with less time.
            for spare in (10.0, 25.0, 50.0, 100.0, 200.0):
                track = self.air.sortie(planner.plan(worth, spare), self.home)
                if track[-1, 3] <= spec.usable_s:
                    break
            else:
                continue
            s = Sortie(drone, start_s, track)
            looks = Looks(self.air, [s])
            # Same goal as inside the search: see a lot, and see it early.
            firsts = np.unique(looks.cell, return_index=True)
            c, first = firsts[0], looks.when[firsts[1]] - start_s
            score = float((worth.ravel()[c] * (1 - planner.early * first / spec.usable_s)).sum())
            if score > best_score:
                best, best_score = (s, looks), score
        return best


def plan_mission(air: Airspace, forecast, home_cell, horizon_min: float = 180.0, drones: int = 1, already: Looks | None = None, planner: ShiftedPlanners | None = None, delay_s: float = 0.0):
    """Plan battery after battery until ``horizon_min``.

    ``forecast``: a ``Forecast``, or one heat map for someone who stays put. Each
    flight is planned on the map for the middle of its battery, and knows only
    about flights that were launched before it.

    Returns ``(sorties, maps)``. ``maps`` holds ``(minute, heat map)`` after each
    battery, for the case where nobody has been found yet.
    """
    planner = planner or ShiftedPlanners(air, home_cell)
    if not isinstance(forecast, Forecast):
        forecast = Forecast([1.0], [np.asarray(forecast, dtype="float64")])
    belief = Belief(air, forecast)
    if already is not None:
        belief.look(already.count)
    free = [delay_s] * drones
    sorties: list[Sortie] = []
    maps = []
    while True:
        d = int(np.argmin(free))
        if free[d] + air.spec.usable_s > horizon_min * 60 + 1 or belief.total().sum() < 1e-6:
            break
        belief.wait((free[d] + air.spec.usable_s / 2) / 60)
        flight = planner.fly(belief.worth(), d + 1, free[d])
        if flight is None:
            break
        s, looks = flight
        sorties.append(s)
        free[d] = s.end_s + air.spec.swap_min * 60
        belief.look(looks.count)
        after = belief.copy()
        after.wait(s.end_s / 60)
        left = after.total()
        maps.append((s.end_s / 60, left / left.sum()))
    return sorties, maps
