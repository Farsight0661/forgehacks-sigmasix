"""Does steep ground really lower the likelihood?

    python scripts/check_steepness.py

Compares cells at the same distance from the last-seen point, so the answer is
about steepness and not about being further away. 1.0 means "as likely as the
average cell at that distance". Uses the validation park only.
"""
import json

import _setup_path  # noqa: F401
import numpy as np

from sarplanner.config import REPO_ROOT, area_names
from sarplanner.heatmap.features import FEATURES
from sarplanner.heatmap.model import LikelihoodModel
from sarplanner.heatmap.scenarios import SNAPSHOT_HOURS, Park, counts
from sarplanner.hikers.subjects import SUBJECTS

BANDS = [0, 10, 20, 30, 40, 50, 90]


def main():
    model, rng = LikelihoodModel.load(), np.random.default_rng(11)
    park = Park.load(area_names("validation")[0])
    slope = park.feats.static["slope_deg"].ravel()
    off_path = park.feats.static["on_path"].ravel() == 0
    dry = park.feats.walk.lake.ravel() == 0
    band = np.digitize(slope, BANDS) - 1
    total = {k: np.zeros(len(BANDS) - 1) for k in ("model", "simulated", "model_off", "simulated_off")}
    same_cell = []
    for _ in range(12):
        start = park.last_seen(rng)
        fs = park.feats.from_start(start)
        ring = (fs["distance_km"].ravel() / 0.25).astype(int)
        use = dry & (ring < 16)
        for name, subj in SUBJECTS.items():
            h = 3
            hours = float(SNAPSHOT_HOURS[h])
            p = model.density(park.feats, fs, name, hours).ravel()
            k = counts(park.people(start, subj, 20000, int(rng.integers(1 << 30)))[:, h], park.shape).ravel() / 20000
            for sel, tag in ((use, ""), (use & off_path, "_off")):
                n = np.maximum(np.bincount(ring[sel], minlength=99), 1)
                for key, v in (("model", p), ("simulated", k)):
                    mean = np.bincount(ring[sel], v[sel], minlength=99) / n
                    total[key + tag] += np.bincount(band[sel], v[sel], minlength=len(BANDS) - 1)
                    exp_key = "expected_" + key + tag
                    total.setdefault(exp_key, np.zeros(len(BANDS) - 1))
                    total[exp_key] += np.bincount(band[sel], mean[ring[sel]], minlength=len(BANDS) - 1)
            # Same cells, only the slope number changed: 15 against 45 degrees.
            x = park.feats.matrix(fs, name, hours, np.nonzero(use & off_path)[0][::40])
            j = FEATURES.index("slope_deg")
            a, b = x.copy(), x.copy()
            a[:, j], b[:, j] = 15, 45
            same_cell.append(model.trees.predict(b).mean() / model.trees.predict(a).mean())
    out = {"park": park.name, "slope_bands_deg": [f"{a}-{b}" for a, b in zip(BANDS, BANDS[1:])]}
    for key in ("model", "simulated", "model_off", "simulated_off"):
        out[key.replace("_off", "_off_trail") + "_likelihood_vs_same_distance"] = (total[key] / total["expected_" + key]).round(2).tolist()
    out["model_45deg_vs_15deg_nothing_else_changed"] = round(float(np.mean(same_cell)), 2)
    print(json.dumps(out, indent=1))
    (REPO_ROOT / "results" / "steepness.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
