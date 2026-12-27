# Test results and how they were made

* `hiker_check.json`: simulated people against published search statistics (`scripts/check_hikers.py`).
* `steepness.json`: does steep ground lower the likelihood? (`scripts/check_steepness.py`, validation park).
* `model_test.json`: heat-map scores in the three test parks (`scripts/evaluate_model.py`).
* `launch_roads_training_parks.json`, `launch_on_foot_training_parks.json`: launch-spot trials, training parks only.
* `v4/`: **the current results.** The side-by-side in the three test parks (`scripts/run_benchmark.py`): 3 hours with 1 to 4 drones, one drone on a bad day and a good day, and 12 hours with 1 and 4 drones. The web page reads copies of the 3-hour and 12-hour files. Every search and person behind them is in `../data/simulations/`.
* `repeat_trees_training_parks.json`: should TRACE trust a second pass over the same trees? (`scripts/check_repeat_trees.py`)
* `time_training_parks_12h.json`, `time_lassen_12h.json`: did moving the map on with time help? Practice parks only.

Replaced. Kept for the record, not to be quoted or compared with the current results as progress:

* `v3_forest_layer_wrong/`: right drone, but a tree map that missed most trees in some parks.
* `benchmark_v2.json`: guessed drone settings (`--spec first_guess`), the same tree map, and people frozen at launch.
* `v1_before_steepness_fix/`: everything from the first version (commit c8c11ab). Steep ground wrongly raised the likelihood.

The launch-spot trials also used the guessed drone settings and the old tree map.

## The steepness fix

In the first version, simulated people slowed down on steep ground but did not
avoid it, so they piled up there and the model learned that steep ground was
*more* likely. We changed where they choose to walk, not how fast they go.

Real data (Jacobs, "Terrain Based Probability Models for SAR", mra.org) found no
increase on steep ground for lost-person searches, though off-trail rescues did
show one above 35 degrees. So "steep is not more likely" is backed by evidence,
and "steep is less likely" is our own modelling choice.

Strengths tried, on training parks and the validation park, as (preference for
easy ground, avoidance above 20 degrees): first a version without the second
part at 0, 1, 1.5, 2 and 3, which still piled people up above 50 degrees; then
(1, 3), (1, 5), (1, 8), (1.5, 5) and (0.5, 8). We chose (1.5, 8) by judgement as
the next step along that line, then checked it, using only slope shares and the
published distances. TRACE's lead was not looked at.

The model was trained twice after the fix. The first still favoured 45 over 15
degrees by 1.44 times with nothing else changed, so the second is not allowed to
raise its score with slope.

## Launch spots

Launching from another roadside spot, moving between batteries, or carrying the
drone in on foot gave no gain on the training parks, for TRACE or for the square.
Both trials used the fixed walkers. The roadside trial used the first model
trained after the fix, and the on-foot trial used the final model; both files say
"c8c11ab plus uncommitted changes" because they ran before that work was
committed. The integrity check then bounded the possible gain with the final
version: launching from the last-seen point at no cost adds 0.5 points for TRACE
and 1.4 for the square. We kept the simplest rule: launch from the road nearest the last-seen point.
