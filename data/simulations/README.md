# The data behind the results

Everyone in here is **simulated**. No real person or real search is recorded.

Files ending in `.csv.gz` are zipped spreadsheets. On Windows, unzip them with 7-Zip and
open them in Excel, or read them in Python with `pandas.read_csv(name, comment="#")`. The
first line of each says which version of the code made it.

## One folder per test run

| Folder | What was tested |
|---|---|
| `3h/` | **The main result.** 1, 2, 3 and 4 drones, 3 hours of searching |
| `3h_cautious/`, `3h_optimistic/` | One drone on a bad day and on a good day (see `docs/DRONE.md`) |
| `12h/` | The same searches carried on for 12 hours, 1 and 4 drones |

Every run has the same 360 searches (120 in each of three parks the model never saw)
and the same 30 simulated people in each.

| File | One row is | What is in it |
|---|---|---|
| `searches.csv.gz` | a search | park, type of person, hours missing, last-seen point, launch point, seed |
| `people.csv.gz` | a person | the minute each method spotted them. Empty = never found |
| `walks.csv.gz` | a person every 10 minutes | where they were. Empty = outside the search area |
| `people_other_habits.csv.gz` | a person | the same for people with different walking habits (a stress test) |
| `people_first_rules.csv.gz` | a person | the same for people following our first, flawed walking rules (a stress test) |

`search` and `person` link the files together. `luck` is the person's dice roll: a low
number means they are hard to spot. It is the same for every method, so nobody gets
lucky dice.

### Reading a column name

`smart_nearest_1drones_move_fresh` means:

* `smart`: the method. `smart` is TRACE, `lawnmower` and `expanding_square` are the
  standard patterns, `smart_fixed_map` is TRACE without moving its map on with time, and
  `smart_rings` is our planner with a simple "distance from last seen" map.
* `nearest`: launched from the nearest road.
* `1drones`: how many drones.
* `move` or `stay`: the person may walk on during the search, or stays put.
* `fresh` or `once`: every pass over someone under trees is a fresh chance, or they get
  one chance per place. The truth is in between, so we quote both.

## Other data

* `terrain/<park>/`: the maps of all 11 parks. `terrain_wide.npz` is the 16 km map people
  walk on and `terrain.npz` is the 8 km search area. Height is from USGS 3DEP, trails,
  roads, water and buildings from OpenStreetMap contributors (ODbL) through Overture Maps,
  and forest from ESA WorldCover 2021 (CC BY 4.0).
* `../../results/`: summaries, checks on the practice parks, and earlier runs that have
  been replaced. Those folders say so in their name or README.
* `../../web/data/`: the summary files the web page reads.

## Making it all again

```
pip install -r requirements.txt
# put the maps where the scripts look for them (Windows: copy the folders by hand)
mkdir -p data/processed && cp -r data/simulations/terrain/* data/processed/

python scripts/run_benchmark.py --drones 1 2 3 4 --data data/simulations/3h
python scripts/run_benchmark.py --spec cautious --drones 1 --data data/simulations/3h_cautious --out cautious.json
python scripts/run_benchmark.py --spec optimistic --drones 1 --data data/simulations/3h_optimistic --out optimistic.json
python scripts/run_benchmark.py --drones 1 4 --horizon 720 --data data/simulations/12h --out web/data/benchmark_12h.json
```

Together they take about three hours on a 4-core computer. The random seed is fixed, so
you get the same people and the same results.

**Not saved here: the training set.** The model learned from 3.36 million simulated people,
about 3 million rows, which is too big for GitHub. `python scripts/train_model.py` makes the
same people again (seed 1) and retrains the model in about three minutes. We tried it: the
people are identical and the model matches except for rounding beyond the 12th digit. Keep the
shipped `models/likelihood.json.gz` if you want exactly our results.

**Also not saved: every flight path of every method**, for size. The commands above fly
them again exactly. The demo flights are in `web/data/plan.json`.
