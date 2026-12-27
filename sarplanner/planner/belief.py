"""What TRACE believes while the search goes on.

Two things change the heat map during a search: ground that was searched without
finding anyone becomes less likely, and time passes, so the person may have walked
on. ``Forecast`` holds the trained model's map for later and later hours.
``Belief`` moves likelihood along with it and remembers what has been searched.
"""

from __future__ import annotations

import numpy as np

from .flight import Airspace, Sortie, merge_looks


class Forecast:
    """The heat map for each moment of the search, if nobody were looking.

    ``hours`` are hours missing, ``maps`` the model's map at each of them. In between,
    the maps are blended by the logarithm of time, like the model's distance rings.
    One map means "the person stays put".
    """

    def __init__(self, hours, maps):
        # Divide everything by the first total: chance *if inside at launch*. Later
        # totals drop as people walk out of the area.
        total = maps[0].sum()
        self.hours, self.maps = np.asarray(hours, dtype="float64"), [m / total for m in maps]

    @property
    def still(self) -> bool:
        return len(self.maps) == 1

    def at(self, minute: float) -> np.ndarray:
        if self.still:
            return self.maps[0]
        x = np.interp(np.log(self.hours[0] + minute / 60), np.log(self.hours), np.arange(len(self.hours)))
        i = min(int(x), len(self.maps) - 2)
        return self.maps[i] if x == i else self.maps[i] * (1 - (x - i)) + self.maps[i + 1] * (x - i)

    def on(self, air: Airspace) -> "Forecast":
        """The same forecast in the airspace's own (smaller) cells."""
        out = object.__new__(Forecast)
        out.hours, out.maps = self.hours, [air.spread(m) for m in self.maps]
        return out


class Belief:
    """Chance that the person is in each cell and has not been spotted.

    Kept in three parts, because nobody knows if a second pass over the same trees
    gets a fresh chance (docs/DRONE.md):
      fresh   if every pass is a fresh chance
      new     if trees give one chance only, and this person hasn't had theirs here
      missed  if trees give one chance only, and it is used up
    Someone who walks on to another cell counts as ``new`` there.
    """

    def __init__(self, air: Airspace, forecast: Forecast):
        self.air, self.forecast, self.minute = air, forecast, 0.0
        self.now = forecast.at(0.0)
        self.fresh, self.new, self.missed = self.now.copy(), self.now.copy(), np.zeros_like(self.now)
        self.trees = air.terrain["forest"] == 1

    def copy(self) -> "Belief":
        out = object.__new__(Belief)
        out.__dict__.update(self.__dict__)
        return out

    def wait(self, minute: float) -> None:
        """Let time pass until ``minute``.

        Where the model's map falls, the same share of what is still unsearched
        there moves on. It is shared out over the cells where the map rises. If the
        map's total falls, that part has left the area and is dropped. If the total
        rises, nothing is added: nobody walks in from outside.
        """
        if self.forecast.still or minute <= self.minute:
            return
        later = self.forecast.at(minute)
        change = later - self.now
        stay = np.where(change < 0, later / np.maximum(self.now, 1e-300), 1.0)
        rise = np.maximum(change, 0.0)
        out, into = -np.minimum(change, 0.0).sum(), rise.sum()
        share = rise / max(out, into, 1e-300)
        go = 1.0 - stay
        moved, moved_once = float((self.fresh * go).sum()), float(((self.new + self.missed) * go).sum())
        self.fresh = self.fresh * stay + moved * share
        self.new = self.new * stay + moved_once * share
        self.missed = self.missed * stay
        self.now, self.minute = later, minute

    def look(self, count: np.ndarray) -> tuple[float, float]:
        """The camera passed over each cell ``count`` times and saw nobody. Returns the
        chance it would have spotted the person: (fresh chances, one chance)."""
        see = self.air.see
        miss = (1 - see) ** count
        seen, seen_trees = count > 0, self.trees & (count > 0)
        before = float(self.fresh.sum()), float((self.new + self.missed).sum())
        self.fresh = self.fresh * miss
        self.missed = np.where(seen_trees, self.missed + self.new * (1 - see), self.missed)
        self.new = np.where(seen, np.where(self.trees, 0.0, self.new * miss), self.new)
        return before[0] - float(self.fresh.sum()), before[1] - float((self.new + self.missed).sum())

    def worth(self) -> np.ndarray:
        """Chance that one more look at each cell spots the person."""
        f = self.air.fresh
        return self.air.see * (f * self.fresh + (1 - f) * self.new)

    def total(self) -> np.ndarray:
        """The heat map: chance the person is there and not spotted yet."""
        f = self.air.fresh
        return f * self.fresh + (1 - f) * (self.new + self.missed)


def chance_found(air: Airspace, sorties: list[Sortie], start: Belief, minutes, step: int = 5) -> tuple[np.ndarray, np.ndarray]:
    """Chance of having found the person by each minute, for any flights, if the
    forecast is right: (every pass a fresh chance, trees give one chance only).
    The map is moved on every ``step`` minutes."""
    minutes = np.asarray(minutes)
    b = start.copy()
    whole = float(b.fresh.sum()), float((b.new + b.missed).sum())
    looks = merge_looks(air, sorties)
    order = np.argsort(looks.when, kind="stable")
    cell, when = looks.cell[order], looks.when[order] / 60
    got = np.zeros((2, int(minutes.max()) + 1))
    edges = np.searchsorted(when, np.arange(got.shape[1]), side="right")
    for m in range(1, got.shape[1]):
        if m % step == 0:
            b.wait(m)
        got[:, m] = got[:, m - 1]
        part = cell[edges[m - 1] : edges[m]]
        if len(part):
            got[:, m] += b.look(np.bincount(part, minlength=b.now.size).reshape(b.now.shape))
    return got[0][minutes] / whole[0], got[1][minutes] / whole[1]
