"""Train the likelihood model on simulated lost people.

    python scripts/train_model.py

For many random cases in the seven training parks, thousands of simulated
people walk away from the last-seen point. The model learns how many end up in
each map cell. The validation park picks how long to train. Test parks are not
touched here; see scripts/evaluate_model.py.
"""
import argparse
import time

import _setup_path  # noqa: F401
import lightgbm as lgb
import numpy as np

from sarplanner.config import area_names
from sarplanner.heatmap.features import FEATURES
from sarplanner.heatmap.model import LikelihoodModel
from sarplanner.heatmap.rings import EDGES_KM, Rings
from sarplanner.heatmap.scenarios import SNAPSHOT_HOURS, Park, counts
from sarplanner.hikers.subjects import SUBJECTS


def make_rows(park, starts, people, hours_per_case, rng, n_hit=700, n_miss=500):
    """Training rows: cells people ended in, plus a sample of empty ones.
    Weights undo the sampling, so the model still learns the true rates.

    Also adds up how many people end in each distance ring, for ``Rings``.
    """
    X, y, w, tag = [], [], [], []
    shape = (len(SUBJECTS), len(SNAPSHOT_HOURS), len(EDGES_KM) - 1)
    ring_people, ring_cells = np.zeros(shape), np.zeros(shape)
    for _ in range(starts):
        start = park.last_seen(rng)
        from_start = park.feats.from_start(start)
        ring = np.digitize(from_start["distance_km"].ravel(), EDGES_KM) - 1
        for s, (name, subj) in enumerate(SUBJECTS.items()):
            pos = park.people(start, subj, people, int(rng.integers(1 << 30)))
            use = rng.choice(len(SNAPSHOT_HOURS), hours_per_case, replace=False)
            for h in range(len(SNAPSHOT_HOURS)):
                k = counts(pos[:, h], park.shape).ravel()
                ring_people[s, h] += np.bincount(ring, weights=k, minlength=shape[2]) / people
                ring_cells[s, h] += np.bincount(ring, minlength=shape[2])
                if h not in use:
                    continue
                for idx, take in ((np.nonzero(k)[0], n_hit), (np.nonzero(k == 0)[0], n_miss)):
                    if not len(idx):
                        continue
                    pick = rng.choice(idx, min(take, len(idx)), replace=False)
                    X.append(park.feats.matrix(from_start, name, float(SNAPSHOT_HOURS[h]), pick))
                    y.append(k[pick] / people)
                    w.append(np.full(len(pick), len(idx) / len(pick)))
                    tag.append(np.full(len(pick), s * 100 + h))
    return np.concatenate(X), np.concatenate(y), np.concatenate(w), np.concatenate(tag), ring_people, ring_cells


def relative_to_rings(X, y, w, tag, rings, people):
    """Ask the trees for "how many times likelier than the rings say".
    Weighting by the ring share keeps this an exact Poisson count model: a
    row's weight is the number of people the rings expect it to stand for."""
    expected = np.empty(len(y))
    names = list(SUBJECTS)
    for t in np.unique(tag):
        m = tag == t
        expected[m] = rings.share(X[m, FEATURES.index("distance_km")], names[t // 100], SNAPSHOT_HOURS[t % 100])
    return y / expected, w * expected * people


def poisson_loss(y, p, w):
    p = np.maximum(p, 1e-9)
    return float(np.average(p - y * np.log(p), weights=w))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--starts", type=int, default=40, help="last-seen points per training park")
    p.add_argument("--people", type=int, default=4000, help="simulated people per case")
    p.add_argument("--hours-per-case", type=int, default=3)
    p.add_argument("--trees", type=int, default=400, help="most trees to try")
    p.add_argument("--seed", type=int, default=1)
    args = p.parse_args()
    rng = np.random.default_rng(args.seed)

    t0 = time.time()
    parts = [make_rows(Park.load(n), args.starts, args.people, args.hours_per_case, rng) for n in area_names("train")]
    X, y, w, tag = (np.concatenate([p[i] for p in parts]) for i in range(4))
    rings = Rings.fit(list(SUBJECTS), SNAPSHOT_HOURS, sum(p[4] for p in parts), sum(p[5] for p in parts))
    del parts
    y, w = relative_to_rings(X, y, w, tag, rings, args.people)
    Xv, yv, wv, tagv, *_ = make_rows(Park.load(area_names("validation")[0]), 15, args.people, args.hours_per_case, rng)
    yv, wv = relative_to_rings(Xv, yv, wv, tagv, rings, args.people)
    cases = len(area_names("train")) * args.starts * len(SUBJECTS)
    print(f"{cases} cases, {cases * args.people:,} simulated people, {len(y):,} rows ({time.time() - t0:.0f} s)")

    params = {
        "objective": "poisson", "learning_rate": 0.06, "num_leaves": 63, "lambda_l2": 5.0,
        "min_sum_hessian_in_leaf": 200.0,  # every rule must rest on about 100 people or more
        "poisson_max_delta_step": 0.7, "boost_from_average": False, "feature_fraction": 0.8,
        # Steeper ground may never score higher just for being steep.
        "monotone_constraints": [-1 if f == "slope_deg" else 0 for f in FEATURES], "monotone_constraints_method": "advanced",
        "metric": "poisson", "seed": args.seed, "verbosity": -1,
    }
    train = lgb.Dataset(X, y, weight=w, feature_name=FEATURES, free_raw_data=True)
    valid = lgb.Dataset(Xv, yv, weight=wv, reference=train)
    trees = lgb.train(params, train, args.trees, valid_sets=[valid], callbacks=[lgb.early_stopping(30, verbose=False)])
    before, base = poisson_loss(yv, np.ones(len(yv)), wv), poisson_loss(yv, trees.predict(Xv), wv)
    print(f"trained {trees.best_iteration} trees ({time.time() - t0:.0f} s), validation loss {before:.4f} (rings only) -> {base:.4f}")

    # Which inputs matter: how much worse the validation score gets when one is shuffled.
    drop = {}
    for j, name in enumerate(FEATURES):
        Xs = Xv.copy()
        Xs[:, j] = rng.permutation(Xs[:, j])
        drop[name] = round(poisson_loss(yv, trees.predict(Xs), wv) - base, 4)
    drop = dict(sorted(drop.items(), key=lambda kv: -kv[1]))
    print("most useful inputs:", ", ".join(f"{k} {v}" for k, v in list(drop.items())[:8]))

    info = {
        "train_parks": area_names("train"), "validation_parks": area_names("validation"), "cases": cases,
        "simulated_people": cases * args.people, "rows": len(y), "trees": int(trees.best_iteration), "input_importance": drop,
    }
    print("saved", LikelihoodModel(trees, rings, info).save())


if __name__ == "__main__":
    main()
