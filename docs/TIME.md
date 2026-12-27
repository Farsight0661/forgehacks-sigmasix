# Time passing during a search

A search takes hours, and lost people often keep walking. This is how TRACE and our
tests handle that.

**The simulated people walk on.** Each one stops when their moving time runs out.
Those times follow published figures for real lost hikers: a quarter stop almost at
once, half by about 3 hours, three quarters by about 6 (sources in
`sarplanner/hikers/subjects.py`). A look from the drone counts only if the person is in
that spot at that moment. Someone can walk into ground that was already searched, or
leave a spot before the drone gets there.

**TRACE's map moves on too.** The trained model can say where people are likely to be
after any number of hours missing, up to 24. During the search TRACE asks it about later
and later hours:

* Where the model's map falls, the same share of the likelihood still unsearched
  there moves away.
* It is shared out over the cells where the model's map rises. It counts as not
  yet looked at there, so ground searched early can become worth checking again.
* If the model's total falls, that part has left the area and is dropped. If the
  total rises, nothing is added.
* Each flight is planned on the map for the middle of its battery.

TRACE never sees the simulated people or their paths.

**What this simplifies.** Likelihood that moves is shared over every rising cell, near
or far, so on paper it can jump across the map. It also misses people swapping places:
if as many walk into a spot as walk out, the map there doesn't change. The square and
the lawnmower fly fixed patterns and can't react to time at all.

**Did moving the map on help? No.** On the seven training parks and lassen, TRACE found
the same share of people with and without it: 33.3% against 33.1% in 3 hours, and 50.8%
against 50.7% in 12 (one drone, training parks, fresh-chance count). The strict count is
also level. For people who stay put it is slightly worse after 12 hours, by 2 to 3%.
Only about 1 in 6 simulated people were still moving once the search began. We keep it
because it matches how people behave, not because it scores better
(`results/time_training_parks_12h.json`, `results/time_lassen_12h.json`).

The final test, in three other parks, says much the same, with one exception. With four
drones over 12 hours, moving the map on found 0.8 to 1.0 more people in every 100 (1.02 to
1.03 times as many). For people who stay put it found 0.3 to 1.5 fewer in every 100. Both
are small, so we don't claim it as a gain.

**Searching for 12 hours.** We also run a 12-hour search, beside the 3-hour one. FEMA's
glossary puts a normal operational period at
[12 to 24 hours](https://training.fema.gov/emiweb/is/icsresource/assets/Glossary%20of%20Related%20Terms.pdf).
The length was fixed before any corrected result was seen. It assumes the crew, the
weather and a supply of charged batteries all last: up to 31 batteries for each drone.
