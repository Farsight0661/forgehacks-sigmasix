"""Where to launch from: the nearest road, a better road, or a new one per battery.

The team arrives by vehicle at the road nearest the last-seen point. Launching
from anywhere else costs driving time first, measured along the roads on the
map (never in a straight line). Moving between batteries costs packing up,
driving and setting up, and the drone stays on the ground meanwhile.

``mode`` is one of
  nearest  everyone launches from the road nearest the last-seen point
  hike     the team may instead carry the drone in on foot to the last-seen
           point, and starts searching once it has walked there
  pick     the whole team drives once, before the first flight, to one spot
  move     each drone has its own pilot and vehicle and may relocate before
           any battery

Every search method gets the same spots, speeds and rules. TRACE chooses with
its heat map. The patterns choose the spot that lets them cover the most of
their pattern, which is their own goal.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..formats.grid import Grid
from .baselines import fly_pattern, pattern_battery
from .belief import Belief, Forecast, chance_found
from .flight import Airspace, Sortie
from .likelihood import ShiftedPlanners, plan_mission

MODES = ("nearest", "hike", "pick", "move")


@dataclass(frozen=True)
class TeamSpec:
    """Assumptions about the people on the ground, not measurements."""

    drive_kmh: float = 25.0  # slow mountain roads
    pack_and_setup_min: float = 5.0  # on top of the battery swap, when moving
    walk_speed: float = 0.7  # of an unloaded adult, carrying drone and batteries
    spots: int = 12  # most launch spots to consider
    spacing_m: float = 500.0


class LaunchSites:
    """Launch spots reachable by road from the first one, and driving times."""

    def __init__(self, terrain: Grid, last_seen, travel_h: np.ndarray | None = None, team: TeamSpec = TeamSpec()):
        """``travel_h``: walking hours between the last-seen point and every cell
        (``TerrainFeatures.from_start``), needed for the ``hike`` mode."""
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import dijkstra

        self.team, self.split = team, 1
        self.last_seen, self.travel_h = (int(last_seen[0]), int(last_seen[1])), travel_h
        road = terrain["road"] == 1
        cells = np.argwhere(road)
        if not len(cells):
            self.cells, self.drive_s = np.array([last_seen], dtype=int), np.zeros((1, 1))
            return
        first = int(((cells - np.asarray(last_seen)) ** 2).sum(1).argmin())
        # Road network: neighbouring road cells are joined.
        index = np.full(road.shape, -1)
        index[road] = np.arange(len(cells))
        a, b, d = [], [], []
        padded = np.pad(index, 1, constant_values=-1)
        for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
            j = padded[cells[:, 0] + 1 + dr, cells[:, 1] + 1 + dc]
            ok = j >= 0
            a.append(np.nonzero(ok)[0]), b.append(j[ok]), d.append(np.full(ok.sum(), terrain.cell_size_m * np.hypot(dr, dc)))
        graph = coo_matrix((np.concatenate(d), (np.concatenate(a), np.concatenate(b))), shape=(len(cells),) * 2).tocsr()
        # Spread spots out: keep adding the reachable road cell furthest from the rest.
        chosen = [first]
        metres = [dijkstra(graph, directed=False, indices=first)]
        reach = np.isfinite(metres[0])
        while len(chosen) < team.spots:
            gap = np.min([np.hypot(*(cells - cells[i]).T) for i in chosen], axis=0) * terrain.cell_size_m
            gap[~reach] = -1
            nxt = int(gap.argmax())
            if gap[nxt] < team.spacing_m:
                break
            chosen.append(nxt)
            metres.append(dijkstra(graph, directed=False, indices=nxt))
        self.cells = cells[chosen]  # [0] is the road nearest the last-seen point
        self.drive_s = np.array([m[chosen] for m in metres]) / (team.drive_kmh / 3.6)

    def on(self, air: Airspace) -> "LaunchSites":
        """The same spots in the airspace's own (smaller) cells."""
        self.cells, self.last_seen = air.cells(self.cells), tuple(int(v) for v in air.cells(self.last_seen))
        self.split *= air.split
        return self

    def choices(self, mode: str) -> list[tuple[tuple[int, int], float]]:
        """(launch cell, seconds before the first flight) for one shared spot."""
        near = (int(self.cells[0][0]), int(self.cells[0][1]))
        if mode == "nearest":
            return [(near, 0.0)]
        if mode == "hike":
            if self.travel_h is None:
                raise ValueError("hike needs travel_h")
            walk = float(self.travel_h[near[0] // self.split, near[1] // self.split]) / self.team.walk_speed * 3600 + self.team.pack_and_setup_min * 60
            return [(near, 0.0), (self.last_seen, walk)]
        return [((int(c[0]), int(c[1])), float(self.drive_s[0, i])) for i, c in enumerate(self.cells)]


def plan_smart(air: Airspace, p: np.ndarray, sites: LaunchSites, horizon_min: float, drones: int = 1, mode: str = "nearest"):
    """TRACE's sorties for a launch mode. Uses only the heat map ``p``."""
    if mode == "move":
        return _roam(air, sites, horizon_min, drones, _SmartBattery(p, [ShiftedPlanners(air, c) for c in sites.cells]))
    best, best_score, options = [], -1.0, sites.choices(mode)
    start = Belief(air, p if isinstance(p, Forecast) else Forecast([1.0], [np.asarray(p, dtype="float64")]))
    minutes = np.arange(0, horizon_min + 1, 5)
    for cell, delay in options:
        s = plan_mission(air, p, cell, horizon_min, drones, delay_s=delay)[0]
        score = chance_found(air, s, start, minutes)[0].mean() if s and len(options) > 1 else 0.0
        if score > best_score:
            best, best_score = s, score
    return best


def plan_pattern(air: Airspace, points: list[np.ndarray], sites: LaunchSites, horizon_min: float, mode: str = "nearest"):
    """A fixed pattern's sorties for a launch mode."""
    if mode == "move":
        return _roam(air, sites, horizon_min, len(points), _PatternBattery(air, points, sites))
    best, best_score = [], -1
    for cell, delay in sites.choices(mode):
        done: list[int] = []
        s = fly_pattern(air, points, cell, horizon_min, delay_s=delay, done=done)
        if sum(done) > best_score:
            best, best_score = s, sum(done)
    return best


class _SmartBattery:
    """Next flight for TRACE: most probability found per minute, driving included."""

    def __init__(self, p, planners):
        if not isinstance(p, Forecast):
            p = Forecast([1.0], [np.asarray(p, dtype="float64")])
        self.belief, self.planners = Belief(planners[0].air, p), planners

    def options(self, drone, spot, start_s):
        out = self.planners[spot].fly(self.belief.worth(), drone + 1, start_s)
        if out is None:
            return None
        s, looks = out
        then = self.belief.copy()
        then.look(looks.count)
        return s, float(self.belief.total().sum() - then.total().sum()), looks

    def take(self, drone, option):
        self.belief.look(option[2].count)
        self.belief.wait(option[0].end_s / 60)


class _PatternBattery:
    """Next flight for a pattern: most of the pattern covered per minute."""

    def __init__(self, air: Airspace, points, sites: LaunchSites):
        self.air, self.sites = air, sites
        self.dense = [air.fly(p)[:, :2] if len(p) else np.empty((0, 2)) for p in points]
        self.at = [0] * len(points)

    def options(self, drone, spot, start_s):
        pts, i = self.dense[drone], self.at[drone]
        if i >= len(pts):
            return None
        n, track = pattern_battery(self.air, pts[i:], self.sites.cells[spot])
        return None if n == 0 else (Sortie(drone + 1, start_s, track), float(n), i + n)

    def take(self, drone, option):
        self.at[drone] = option[2]

    def skip(self, drone):
        """No spot can reach the next point: leave it out. False when done."""
        self.at[drone] += 1
        return self.at[drone] < len(self.dense[drone])


def _roam(air: Airspace, sites: LaunchSites, horizon_min: float, drones: int, source) -> list[Sortie]:
    spec, team = air.spec, sites.team
    free, spot, flown = [0.0] * drones, [0] * drones, [0] * drones
    out: list[Sortie] = []
    active = set(range(drones))
    while active:
        d = min(active, key=lambda k: free[k])
        best, best_rate = None, 0.0
        in_time = False
        for j in range(len(sites.cells)):
            move = 0.0 if j == spot[d] else sites.drive_s[spot[d], j] + (team.pack_and_setup_min * 60 if flown[d] else 0.0)
            start = free[d] + move
            if start + spec.usable_s > horizon_min * 60 + 1:
                continue
            in_time = True
            opt = source.options(d, j, start)
            if opt is None:
                continue
            rate = opt[1] / (move + float(opt[0].track[-1, 3]) + spec.swap_min * 60)
            if rate > best_rate:
                best, best_rate = (j, opt), rate
        if best is None:
            if in_time and hasattr(source, "skip") and source.skip(d):
                continue
            active.discard(d)
            continue
        spot[d], opt = best
        source.take(d, opt)
        out.append(opt[0])
        flown[d] += 1
        free[d] = opt[0].end_s + spec.swap_min * 60
    return sorted(out, key=lambda s: s.start_s)


__all__ = ["MODES", "LaunchSites", "TeamSpec", "plan_smart", "plan_pattern"]
