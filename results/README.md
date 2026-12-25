# Test results and how they were made

* `hiker_check.json`: simulated people against published search statistics (`scripts/check_hikers.py`).
* `steepness.json`: does steep ground lower the likelihood? (`scripts/check_steepness.py`, validation park).
* `model_test.json`: heat-map scores in the three test parks (`scripts/evaluate_model.py`).
* `launch_roads_training_parks.json`, `launch_on_foot_training_parks.json`: launch-spot trials, training parks only.
* `../web/data/benchmark.json`: the main side-by-side in the three test parks (`scripts/run_benchmark.py`).
* `v1_before_steepness_fix/`: everything from the first version (commit c8c11ab), kept for the record and reproduced independently.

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
