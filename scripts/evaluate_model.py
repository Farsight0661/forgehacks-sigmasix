"""Score the likelihood model on parks it has never seen.

    python scripts/evaluate_model.py

New simulated people walk in the test parks. Each method draws its heat map
without seeing them. We then ask how much of the map you would have to search,
hottest cells first, before reaching half (or 75%) of the people. Less is better.

Methods
  uniform     no idea: every cell the same
  rules       the original hand-written heat map (placeholder.py)
  rings       distance from the last-seen point only
  model       the trained model
  simulator   20,000 fresh simulated people per case, smoothed. This is close
              to the best any model could do here, since it made the test cases.
"""
import argparse
import json

import _setup_path  # noqa: F401
import numpy as np
from scipy import ndimage

from sarplanner.config import REPO_ROOT, area_names
from sarplanner.heatmap.model import LikelihoodModel
from sarplanner.heatmap.placeholder import placeholder_heatmap
from sarplanner.heatmap.scenarios import SNAPSHOT_HOURS, Park, counts
from sarplanner.hikers.subjects import SUBJECTS


def area_needed(p, k, share):
    """Fraction of the map to search, best cells first, to reach ``share`` of people."""
    order = np.argsort(-p.ravel(), kind="stable")
    found = np.cumsum(k.ravel()[order])
    return (np.searchsorted(found, share * found[-1]) + 1) / p.size


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--starts", type=int, default=15, help="last-seen points per park")
    ap.add_argument("--role", default="test", choices=["test", "validation"])
    ap.add_argument("--seed", type=int, default=99)
    args = ap.parse_args()
    model = LikelihoodModel.load()
    rng = np.random.default_rng(args.seed)
    rows = []
    for name in area_names(args.role):
        park = Park.load(name)
        g = park.feats.terrain
        for _ in range(args.starts):
            start = park.last_seen(rng)
            fs = park.feats.from_start(start)
            rules = placeholder_heatmap(g, g.cell_center_lonlat(*start))["probability"].astype("float64")
            for s, subj in SUBJECTS.items():
                truth = park.people(start, subj, 3000, int(rng.integers(1 << 30)))
                sim = park.people(start, subj, 20000, int(rng.integers(1 << 30)))
                for h in rng.choice(len(SNAPSHOT_HOURS), 2, replace=False):
                    hours = float(SNAPSHOT_HOURS[h])
                    k = counts(truth[:, h], park.shape)
                    if k.sum() < 100:
                        continue
                    maps = {
                        "uniform": np.ones(park.shape),
                        "rules": rules,
                        "rings": model.rings.share(fs["distance_km"], s, hours),
                        "model": model.density(park.feats, fs, s, hours),
                        "simulator": ndimage.gaussian_filter(counts(sim[:, h], park.shape).astype("float64"), 1.0),
                    }
                    for m, p in maps.items():
                        p = np.maximum(p, 0) / p.sum()
                        p = 0.999 * p + 0.001 / p.size  # no method may say "impossible"
                        rows.append({
                            "park": name, "subject": s, "hours": hours, "method": m,
                            "half": 0.5 if m == "uniform" else area_needed(p, k, 0.5),
                            "most": 0.75 if m == "uniform" else area_needed(p, k, 0.75),
                            "bits": float((k * np.log2(p * p.size)).sum() / k.sum()),
                        })
    out = {"simulated": True, "role": args.role, "parks": area_names(args.role), "cases": len(rows) // 5, "methods": {}, "by_park": {}}

    def summary(sel):
        return {
            "area_to_find_half_pct": round(100 * float(np.median([r["half"] for r in sel])), 2),
            "area_to_find_75pct_pct": round(100 * float(np.median([r["most"] for r in sel])), 2),
            "bits_better_than_uniform": round(float(np.mean([r["bits"] for r in sel])), 2),
        }

    print(f"{out['cases']} cases in {', '.join(out['parks'])}\n{'method':10} {'half':>7} {'75%':>7} {'bits':>6}")
    for m in ("uniform", "rules", "rings", "model", "simulator"):
        sel = [r for r in rows if r["method"] == m]
        out["methods"][m] = summary(sel)
        out["by_park"][m] = {pk: summary([r for r in sel if r["park"] == pk]) for pk in out["parks"]}
        v = list(out["methods"][m].values())
        print(f"{m:10} {v[0]:6.2f}% {v[1]:6.2f}% {v[2]:6.2f}")
    cases = [(a, b) for a, b in zip([r for r in rows if r["method"] == "model"], [r for r in rows if r["method"] == "rings"])]
    out["model_beats_rings_share"] = round(float(np.mean([a["bits"] > b["bits"] for a, b in cases])), 3)
    print("model scores higher than rings in", f"{out['model_beats_rings_share']:.0%} of cases")
    path = REPO_ROOT / "results" / f"model_{args.role}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(out, indent=2))
    print("saved", path)


if __name__ == "__main__":
    main()
