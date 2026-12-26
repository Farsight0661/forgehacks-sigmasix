"""Walk thousands of simulated lost people over real terrain.

Each person starts at the last-seen point with a way of moving (follow the
trail, walk a straight line, follow water downhill, head for a road, wander).
At every step they pick one of the 8 neighbouring cells. Cells that suit their
way of moving are more likely; cliffs and lakes are avoided. Speed depends on
slope (Tobler's hiking function) and on being on or off a trail. They stop when
their moving time runs out, or sometimes when they reach a building or water.

These people are SIMULATED. The settings are tuned to published statistics
(see subjects.py), but this is not a record of real searches.
"""

from __future__ import annotations

from dataclasses import dataclass

import numba as nb
import numpy as np

from ..formats.grid import Grid
from .subjects import Subject

SNAPSHOT_HOURS = np.array([0.5, 1.0, 2.0, 3.0, 4.0, 6.0, 9.0, 12.0, 18.0, 24.0])

EASE = 1.5  # how strongly people prefer ground that is quick to walk on
STEEP = 8.0  # how strongly people avoid slopes above 20 degrees when off the trail
HIST = 40  # cells each person remembers having just walked

DR = np.array([-1, -1, 0, 1, 1, 1, 0, -1])
DC = np.array([0, 1, 1, 1, 0, -1, -1, -1])

#     no U-turn  goal  trail  downhill drainage road  avoid-revisit
_WEIGHTS = np.array(
    [
        [1.6, 2.2, 4.5, 0.0, 0.0, 0.0, 3.0],  # follow_trail
        [1.0, 4.0, 0.7, 0.0, 0.0, 0.0, 1.0],  # straight_line
        [1.0, 1.4, 0.8, 6.0, 0.5, 0.0, 2.0],  # downhill_drainage
        [1.0, 1.0, 2.0, 0.0, 0.0, 4.0, 2.0],  # head_to_road
        [0.8, 0.6, 0.8, 0.0, 0.0, 0.0, 0.0],  # wander
    ]
)


@nb.njit(cache=True)
def _flow_accumulation(elev):
    """How many cells drain through each cell (simple steepest-descent flow)."""
    rows, cols = elev.shape
    acc = np.ones((rows, cols), dtype=np.float32)
    order = np.argsort(-elev.ravel())
    for k in order:
        r, c = k // cols, k % cols
        best, br, bc = 0.0, -1, -1
        for d in range(8):
            rr, cc = r + DR[d], c + DC[d]
            if 0 <= rr < rows and 0 <= cc < cols:
                drop = (elev[r, c] - elev[rr, cc]) / (1.41421 if d % 2 else 1.0)
                if drop > best:
                    best, br, bc = drop, rr, cc
        if br >= 0:
            acc[br, bc] += acc[r, c]
    return acc


def flow_accumulation(elev: np.ndarray) -> np.ndarray:
    return _flow_accumulation(elev.astype("float64"))


def lake_mask(water: np.ndarray) -> np.ndarray:
    """Open water people cannot walk across. Streams are only 1-2 cells wide,
    so anything at least 3 cells wide both ways counts as a lake."""
    from scipy import ndimage

    return ndimage.binary_opening(water == 1, np.ones((3, 3))).astype("uint8")


@dataclass
class WalkMap:
    """The terrain layers the walkers need, worked out once per park."""

    elev: np.ndarray
    path: np.ndarray  # trail or road
    lake: np.ndarray
    water: np.ndarray
    building: np.ndarray
    drainage: np.ndarray  # log10 of flow accumulation
    dist_road: np.ndarray
    tan_slope: np.ndarray
    cell_m: float

    @classmethod
    def from_terrain(cls, g: Grid) -> "WalkMap":
        lake = lake_mask(g["water"])
        return cls(
            elev=g["elevation_m"].astype("float64"),
            path=((g["trail"] == 1) | (g["road"] == 1)).astype("uint8"),
            lake=lake,
            water=((g["water"] == 1) & (lake == 0)).astype("uint8"),
            building=g["building"].astype("uint8"),
            drainage=np.log10(flow_accumulation(g["elevation_m"])).astype("float64"),
            dist_road=g["dist_road_m"].astype("float64"),
            tan_slope=np.tan(np.radians(g["slope_deg"].astype("float64"))),
            cell_m=g.cell_size_m,
        )


@nb.njit(cache=True, parallel=True)
def _walk(elev, path, lake, water, building, drainage, dist_road, cell, r0, c0, n, seed,
          speed, off_trail, move_q, mix_cum, stop_building, stop_water, snaps, weights, ease, steep, tan_slope, old_rules):
    rows, cols = elev.shape
    ns = len(snaps)
    out = np.full((n, ns, 2), -1, dtype=np.int16)  # -1 = left the wide map
    pct = np.array([0.0, 0.25, 0.5, 0.75, 0.95, 1.0])
    for a in nb.prange(n):
        np.random.seed(seed + a)
        t_stop = np.interp(np.random.random(), pct, move_q)
        r, c = r0, c0
        heading = np.random.randint(0, 8)
        goal = heading * np.pi / 4  # the direction they believe is right
        b = np.searchsorted(mix_cum, np.random.random())
        t, s = 0.0, 0
        hist_r = np.full(HIST, -9, dtype=np.int64)
        hist_c = np.full(HIST, -9, dtype=np.int64)
        h = 0
        left = False
        score = np.empty(8)
        dt_h = np.empty(8)
        while s < ns:
            if t >= t_stop:
                break
            w = weights[b]
            total = 0.0
            for d in range(8):
                rr, cc = r + DR[d], c + DC[d]
                if rr < 0 or cc < 0 or rr >= rows or cc >= cols:
                    # Walking off the map is allowed; it means "left the area".
                    score[d] = 0.05
                    dt_h[d] = 0.02
                    total += score[d]
                    continue
                if lake[rr, cc]:
                    score[d] = 0.0
                    continue
                dist = cell * (1.41421 if d % 2 else 1.0)
                grade = (elev[rr, cc] - elev[r, c]) / dist
                turn = np.cos((d - heading) * np.pi / 4)
                u = w[0] * turn + w[1] * np.cos(d * np.pi / 4 - goal)
                on_path = path[rr, cc] == 1
                if on_path:
                    u += w[2]
                u -= w[3] * (grade if old_rules else min(max(grade, -0.35), 0.35))  # downhill, but not off cliffs
                u += w[4] * (drainage[rr, cc] - drainage[r, c])
                u += w[5] * (dist_road[r, c] - dist_road[rr, cc]) / dist
                kmh = 6.0 * np.exp(-3.5 * abs(grade + 0.05)) * speed
                if not on_path:
                    kmh *= off_trail
                if old_rules:
                    if not on_path and abs(grade) > 0.6:
                        u -= 6.0 * (abs(grade) - 0.6)
                else:
                    # People prefer easy ground. Without this they would pile up on
                    # steep slopes, simply because crossing them takes so long.
                    u += ease * np.log(kmh / (6.0 * speed))
                    # Crossing a steep face is hard even when walking level along it.
                    if not on_path and tan_slope[rr, cc] > 0.36:  # about 20 degrees
                        u -= steep * (tan_slope[rr, cc] - 0.36)
                for k in range(HIST):
                    if hist_r[k] == rr and hist_c[k] == cc:
                        u -= w[6]
                        break
                score[d] = np.exp(u)
                total += score[d]
                dt_h[d] = dist / 1000.0 / max(kmh, 0.15)
            if total <= 0:
                break  # boxed in by water
            pick = np.random.random() * total
            d = 0
            acc = score[0]
            while acc < pick and d < 7:
                d += 1
                acc += score[d]
            t_next = t + dt_h[d]
            while s < ns and snaps[s] < min(t_next, t_stop):
                out[a, s, 0], out[a, s, 1] = r, c
                s += 1
            if t_next > t_stop:
                break
            hist_r[h % HIST], hist_c[h % HIST] = r, c
            h += 1
            r, c, t, heading = r + DR[d], c + DC[d], t_next, d
            if r < 0 or c < 0 or r >= rows or c >= cols:
                left = True
                break
            if building[r, c] and np.random.random() < stop_building:
                break
            if water[r, c] and np.random.random() < stop_water:
                break
            if np.random.random() < 0.006:  # change plan roughly every 5 km
                b = np.searchsorted(mix_cum, np.random.random())
                goal += np.random.normal(0.0, 0.8)
        if not left:
            while s < ns:
                out[a, s, 0], out[a, s, 1] = r, c
                s += 1
    return out


def simulate(walk: WalkMap, start_cell, subject: Subject, n: int = 4000, seed: int = 0, old_rules: bool = False, hours=SNAPSHOT_HOURS) -> np.ndarray:
    """Positions of ``n`` lost people at each of ``hours`` missing. The same seed
    gives the same walks whatever ``hours`` are asked for.

    Returns an int array ``(n, hours, 2)`` of (row, col); -1 means the person
    walked off the map.

    ``old_rules`` brings back the first version of the walkers, who lingered on
    steep slopes. It is only used to stress-test the planner.
    """
    if walk.lake[start_cell[0], start_cell[1]]:
        raise ValueError("the last-seen point is in a lake")
    return _walk(
        walk.elev, walk.path, walk.lake, walk.water, walk.building, walk.drainage, walk.dist_road, walk.cell_m,
        int(start_cell[0]), int(start_cell[1]), n, int(seed),
        subject.speed, subject.off_trail, np.array(subject.moving_hours), np.cumsum(subject.behaviour_mix) - 1e-12,
        subject.stop_at_building, subject.stop_at_water, np.asarray(hours, dtype="float64"), _WEIGHTS, EASE, STEEP, walk.tan_slope, old_rules,
    )


def random_last_seen(walk: WalkMap, rng: np.random.Generator, centre, reach_m: float = 2000.0) -> tuple[int, int]:
    """A believable last-seen point within ``reach_m`` of ``centre``:
    7 times in 10 on a trail or road, otherwise anywhere that isn't a lake."""
    k = int(reach_m / walk.cell_m)
    r0, c0 = centre
    win = (slice(r0 - k, r0 + k + 1), slice(c0 - k, c0 + k + 1))
    ok = walk.lake[win] == 0
    if rng.random() < 0.7 and (walk.path[win] & ok).any():
        ok = ok & (walk.path[win] == 1)
    rr, cc = np.nonzero(ok)
    i = rng.integers(len(rr))
    return int(rr[i] + r0 - k), int(cc[i] + c0 - k)
