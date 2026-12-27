"""Distance rings: the classic search-and-rescue estimate.

It only knows how far people of each kind tend to get after so many hours, and
ignores trails, slopes and water. The trained model starts from these rings
and learns how the land changes them. It is also a tougher baseline than the
hand-written rules.
"""

from __future__ import annotations

import numpy as np

EDGES_KM = np.concatenate([[0.0, 0.015, 0.045, 0.1], np.geomspace(0.18, 12.0, 24)])
MID_KM = (EDGES_KM[:-1] + EDGES_KM[1:]) / 2


class Rings:
    """``table[subject][hour][ring]`` = log of the share of people per cell."""

    def __init__(self, subjects: list[str], hours: np.ndarray, table: np.ndarray):
        self.subjects, self.hours, self.table = list(subjects), np.asarray(hours), table

    @classmethod
    def fit(cls, subjects, hours, people: np.ndarray, cells: np.ndarray) -> "Rings":
        """``people`` and ``cells``: totals per (subject, hour, ring), where
        ``people`` is a share (0 to 1 per case) and ``cells`` counts map cells."""
        return cls(subjects, hours, np.log(people / np.maximum(cells, 1) + 1e-9))

    def share(self, distance_km, subject: str, hours: float) -> np.ndarray:
        """Expected share of people per map cell at each distance."""
        t = self.table[self.subjects.index(subject)]
        logh = np.log(np.clip(hours, self.hours[0], self.hours[-1]))
        f = np.interp(logh, np.log(self.hours), np.arange(len(self.hours)))
        lo = min(int(f), len(self.hours) - 2)
        row = t[lo] * (1 - (f - lo)) + t[lo + 1] * (f - lo)
        return np.exp(np.interp(distance_km, MID_KM, row))
