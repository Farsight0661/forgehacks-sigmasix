"""The trained likelihood model: gradient-boosted trees that score every cell.

Trained by ``scripts/train_model.py`` on simulated lost people in seven parks.
Give it a terrain grid, the last-seen point, who is missing and for how long;
it returns a heat map (docs/FILE_FORMATS.md).
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import numpy as np

from ..config import REPO_ROOT
from ..formats.grid import KIND_HEATMAP, Grid
from ..hikers.simulate import SNAPSHOT_HOURS
from ..planner.belief import Forecast
from .features import FEATURES, TerrainFeatures
from .rings import Rings

MODEL_PATH = REPO_ROOT / "models" / "likelihood.json.gz"


class LikelihoodModel:
    def __init__(self, trees, rings, info: dict | None = None):
        self.trees = trees  # how the land changes the odds
        self.rings = rings  # the starting guess, from distance alone
        self.info = info or {}

    def density(self, feats: TerrainFeatures, start: dict, subject: str, hours: float) -> np.ndarray:
        """Expected share of people per cell. Adds up to about the chance that
        the person is still inside the area."""
        shape = feats.terrain.shape
        x = feats.matrix(start, subject, hours)
        p = self.trees.predict(x).reshape(shape) * self.rings.share(start["distance_km"], subject, hours)
        p[feats.walk.lake == 1] = 0.0
        return p

    def forecast(self, feats: TerrainFeatures, start: dict, subject: str, hours: float, minutes: float):
        """The map now and at every later hour the model was trained on, far enough
        to cover ``minutes`` of searching (24 hours missing at most)."""
        later = [float(h) for h in SNAPSHOT_HOURS if h > hours]
        need = next((i for i, h in enumerate(later) if h >= hours + minutes / 60), len(later) - 1) + 1
        times = [hours, *later[:need]]
        return Forecast(times, [self.density(feats, start, subject, h) for h in times])

    def predict(self, feats: TerrainFeatures, start_cell, subject: str, hours: float) -> Grid:
        p = self.density(feats, feats.from_start(start_cell), subject, hours)
        inside = float(min(p.sum(), 0.99))
        grid = feats.terrain.new_like(
            {"probability": (p / p.sum()).astype("float32")},
            kind=KIND_HEATMAP,
            layer_info={"probability": {"units": "fraction", "description": "Chance the person is in this cell, if they are in the area (sums to 1)"}},
        )
        grid.extra = {"model": "likelihood", "subject": subject, "hours_missing": hours, "chance_inside_area": round(inside, 3)}
        return grid

    def save(self, path: str | Path = MODEL_PATH) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        r = self.rings
        d = {
            "features": FEATURES,
            "info": self.info,
            "rings": {"subjects": r.subjects, "hours": r.hours.tolist(), "table": r.table.round(4).tolist()},
            "trees": self.trees.model_to_string(num_iteration=self.trees.best_iteration),
        }
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump(d, f)
        return path

    @classmethod
    def load(cls, path: str | Path = MODEL_PATH) -> "LikelihoodModel":
        import lightgbm as lgb

        if not Path(path).exists():
            raise SystemExit(f"No trained model at {path}. Run: python scripts/train_model.py")
        with gzip.open(path, "rt", encoding="utf-8") as f:
            d = json.load(f)
        if d["features"] != FEATURES:
            raise SystemExit("The saved model was trained with different inputs. Run: python scripts/train_model.py")
        return cls(lgb.Booster(model_str=d["trees"]), Rings(d["rings"]["subjects"], np.array(d["rings"]["hours"]), np.array(d["rings"]["table"])), d["info"])
