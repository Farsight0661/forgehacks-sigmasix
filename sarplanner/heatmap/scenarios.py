"""Made-up missing-person cases on real terrain, for training and testing."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..config import load_area
from ..formats import load_grid
from ..hikers.simulate import SNAPSHOT_HOURS, WalkMap, random_last_seen, simulate
from ..hikers.subjects import Subject
from .features import TerrainFeatures


@dataclass
class Park:
    """One park: the wide map people walk on and the search area inside it."""

    name: str
    walk: WalkMap  # wide map
    feats: TerrainFeatures  # search area only
    row0: int  # where the search area starts inside the wide map
    col0: int

    @classmethod
    def load(cls, name: str) -> "Park":
        d = load_area(name).processed_dir
        if not (d / "terrain_wide.npz").exists():
            raise SystemExit(f"No terrain for {name}. Run: python scripts/prepare_parks.py --area {name}")
        wide, search = load_grid(d / "terrain_wide.npz"), load_grid(d / "terrain.npz")
        return cls(
            name,
            WalkMap.from_terrain(wide),
            TerrainFeatures(search),
            round((wide.origin_y - search.origin_y) / wide.cell_size_m),
            round((search.origin_x - wide.origin_x) / wide.cell_size_m),
        )

    @property
    def shape(self):
        return self.feats.terrain.shape

    def last_seen(self, rng) -> tuple[int, int]:
        """A random last-seen cell, in search-area rows and columns."""
        centre = (self.row0 + self.shape[0] // 2, self.col0 + self.shape[1] // 2)
        r, c = random_last_seen(self.walk, rng, centre)
        return r - self.row0, c - self.col0

    def people(self, start, subject: Subject, n: int, seed: int, old_rules: bool = False, hours=SNAPSHOT_HOURS) -> np.ndarray:
        """``(n, hours, 2)`` positions in search-area cells; -1 = outside it."""
        out = simulate(self.walk, (start[0] + self.row0, start[1] + self.col0), subject, n, seed, old_rules, hours).astype("int32")
        gone = out[..., 0] < 0
        out[..., 0] -= self.row0
        out[..., 1] -= self.col0
        rows, cols = self.shape
        gone |= (out[..., 0] < 0) | (out[..., 1] < 0) | (out[..., 0] >= rows) | (out[..., 1] >= cols)
        out[gone] = -1
        return out


def counts(cells: np.ndarray, shape) -> np.ndarray:
    """How many people are in each cell (people outside the area are skipped)."""
    ok = cells[:, 0] >= 0
    return np.bincount(cells[ok, 0] * shape[1] + cells[ok, 1], minlength=shape[0] * shape[1]).reshape(shape)


__all__ = ["Park", "counts", "SNAPSHOT_HOURS"]
