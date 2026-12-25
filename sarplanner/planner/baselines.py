"""Search patterns that need no heat map, flown with the same drone and rules.

* ``lawnmower``: back-and-forth lines over the whole area, starting from the
  corner nearest the launch point.
* ``expanding_square``: a square spiral out from the last-seen point. This is a
  standard textbook pattern when you know where someone was last seen, and it
  is much harder to beat than the lawnmower.
"""

from __future__ import annotations

import numpy as np

from .flight import Airspace, Sortie


def lawnmower_points(air: Airspace, home, drones: int = 1) -> list[np.ndarray]:
    """Sweep lines for each drone. Several drones split the area into strips."""
    rows, cols = air.terrain.shape
    k = air.spec.swath_m / air.cell
    lines = np.arange(k / 2 - 0.5, rows, k)
    if home[0] > rows / 2:
        lines = lines[::-1]
    out = []
    for part in np.array_split(lines, drones):
        pts, left = [], home[1] <= cols / 2
        for r in part:
            ends = [(r, 0.0), (r, cols - 1.0)]
            pts += ends if left else ends[::-1]
            left = not left
        out.append(np.array(pts))
    return out


def expanding_square_points(air: Airspace, centre, drones: int = 1) -> list[np.ndarray]:
    """A square spiral. Several drones each take every n-th ring."""
    rows, cols = air.terrain.shape
    k = air.spec.swath_m / air.cell
    out: list[list] = [[] for _ in range(drones)]
    r0, c0 = float(centre[0]), float(centre[1])
    out[0].append((r0, c0))
    for ring in range(1, int(max(rows, cols) / k) + 2):
        h = ring * k
        square = [(-h, -h + k), (-h, h), (h, h), (h, -h), (-h, -h)]
        out[(ring - 1) % drones] += [(r0 + a, c0 + b) for a, b in square]
    clip = np.array([rows - 1.0, cols - 1.0])
    done = []
    for pts in out:
        q = np.clip(np.array(pts), 0, clip)
        keep = np.concatenate([[True], np.any(np.diff(q, axis=0) != 0, axis=1)])
        done.append(q[keep])
    return done


def fly_pattern(air: Airspace, points: list[np.ndarray], home, horizon_min: float = 180.0) -> list[Sortie]:
    """Follow each drone's points, going home to swap whenever the battery says so."""
    spec, sorties = air.spec, []
    for d, pts in enumerate(points):
        if len(pts) == 0:
            continue
        # Split long lines so a battery can end part-way along one.
        dense = air.fly(pts)[:, :2]
        i, t = 0, 0.0
        while i < len(dense) and t + spec.usable_s <= horizon_min * 60 + 1:
            lo, hi = 1, len(dense) - i  # most points that still leave time to get home
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if air.sortie(dense[i : i + mid], home)[-1, 3] <= spec.usable_s:
                    lo = mid
                else:
                    hi = mid - 1
            track = air.sortie(dense[i : i + lo], home)
            if track[-1, 3] > spec.usable_s:
                i += 1  # too far to reach on one battery
                continue
            s = Sortie(d + 1, t, track)
            sorties.append(s)
            i += lo
            t = s.end_s + spec.swap_min * 60
    return sorties
