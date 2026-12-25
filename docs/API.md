# What the web page reads

The page in `web/` can work two ways:

1. **With the planner running** (`python scripts/serve.py`, then open
   http://localhost:8000): it asks for a new plan whenever you change something.
2. **As plain files** with nothing running: it shows `web/data/plan.json` and
   `web/data/benchmark.json`.

Files served by `serve.py` carry the header `X-Trace-Server: 1`, so the page can
tell which case it is in.

## `POST /api/plan`

Send:

```json
{
  "area": "demo",
  "last_seen": {"lat": 40.312, "lon": -105.6455},
  "home": {"lat": 40.3105, "lon": -105.644},
  "subject": "hiker",
  "hours_missing": 3,
  "drones": 1,
  "battery_min": 25,
  "horizon_min": 180,
  "searched": [[{"lat": 40.31, "lon": -105.64}, {"lat": 40.32, "lon": -105.64}]]
}
```

| Field | Meaning | If left out |
|---|---|---|
| `last_seen` | Where the person was last seen. A point in a lake moves to the shore | required |
| `home` | Launch point | nearest road |
| `subject` | `hiker`, `child` or `elderly` (dementia) | `hiker` |
| `hours_missing` | 0.5 to 24 | 3 |
| `drones` | 1 to 6 | 1 |
| `battery_min` | 10 to 60. One fifth is always kept in reserve | 25 |
| `horizon_min` | How many minutes of searching to plan, 10 to 360 | 180 |
| `searched` | Paths already flown with nothing found. The plan starts from the updated map | none |

You get back:

| Field | Meaning |
|---|---|
| `request` | What was planned, with defaults filled in |
| `heatmap` | `rows`, `cols`, `values` (row by row from the north-west, adds up to 1), `corners` (`nw`, `ne`, `se`, `sw`, each `[lon, lat]`) and `chance_inside_area` (a rough estimate) |
| `updates` | The heat map after each battery **if nobody has been found**: `minute`, `rows`, `cols`, `values`. A third of the detail (`cells_per_value` = 3), and the same corners to within a few cells |
| `smart`, `lawnmower`, `expanding_square` | Plans in the waypoint format of [FILE_FORMATS.md](FILE_FORMATS.md), plus `found_by_minute` and `found_by_minute_one_chance`. A plan is `null` if no flight fits |
| `minutes` | 0, 1, 2, ... the minute of each `found_by_minute` value |

`found_by_minute_one_chance` is the stricter count: someone under trees is spotted
on the first pass or never. The truth is in between, so show both as a range
(see [DRONE.md](DRONE.md)).

About `found_by_minute` and `stats.probability_covered`: they are the chance of
having spotted the person **if the heat map is right**. The planner is marking
its own homework there, so use `benchmark.json` for claims about how good it is.

The grid is in metres, so it is slightly rotated against lat/lon. To place cell
`(row, col)`, interpolate between the four corners using
`(col + 0.5) / cols` and `(row + 0.5) / rows`.

A request that can't be planned gets status 400 and `{"error": "why"}`.

## `web/data/plan.json`

The answer to one request (the demo case), in exactly the shape above. Remake it
with `python scripts/plan_search.py`.

## `web/data/benchmark.json`

The batch of simulated searches. Remake it with `python scripts/run_benchmark.py`.

| Field | Meaning |
|---|---|
| `n`, `cases`, `parks` | Simulated people, simulated searches, and the parks used |
| `minutes`, `found_smart`, `found_lawnmower`, `found_expanding_square` | Share of people found by each minute |
| `median_min_*` | Minute by which half were found; `null` if half were never found |
| `faster_share` | Of searches where TRACE or the lawnmower found the person, how often TRACE was sooner |
| `faster_share_vs_expanding_square`, `slower_share_vs_expanding_square` | The same against the expanding square, both ways round |
| `setups` | One entry per number of drones, each with `found_60_min`, `found_end`, `curves`, `median_min`, `smart_vs`, `by_park`, and two stress tests (`different_behaviour`, `old_walkers`). The fields above and below are for one drone. Compare methods only within one entry |
| `methods` | Share found after 60 minutes and at the end, for every method |
| `smart_vs` | "Found N times as many", with the 95% range |
| `by_park`, `by_subject`, `by_hours_missing` | Share found by the end in each group |
| `different_behaviour` | The same test with people who don't walk the way the model learned |

All people in it are **simulated**. Say so next to any number you show.
