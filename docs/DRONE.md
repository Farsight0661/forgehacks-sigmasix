# The drone behind the numbers

Our first benchmark used round numbers for a "small search drone". They were
guesses. This page replaces them with one real drone and one real camera, and
says plainly which numbers are still assumptions. Links were read on
25 December 2026.

**The drone: Freefly Astro. The camera: Wiris Pro thermal.** We picked this pair
because the Astro is sold to public safety teams, it runs PX4 (the same autopilot
software we simulate), and its ground app imports `.plan` mission files, the kind
TRACE writes. We have **not** loaded a TRACE file on a real Astro.

| Setting | Value | Where it comes from |
|---|---|---|
| Battery | 25 min | Maker says "typically 25 to 30 minutes" with this camera, 39 with nothing attached [1, 2]. We take the low end for mountain air, wind and cold |
| Kept in reserve | 20% | **Assumption.** We found no published figure |
| Speed | 10 m/s | Astro's default mission speed [3] |
| Climb / descent | 4 / 3 m/s | Astro on a mission [3] |
| Height above ground | 100 m | Height of the thermal survey our spotting odds come from [4]. The US limit is about 120 m |
| Camera view | 45 degrees wide, 640 dots | Maker [1]. From 100 m that is 83 m of ground, 13 cm per dot, so a person lying down is about 13 dots long. DJI's guide needs 4 dots to notice someone, 15 to recognise a person [5] |
| Strip width | 75 m | 83 m less 10% overlap between passes. The 10% is an **assumption** |
| Chance to spot someone in the open, per pass | 78% | A thermal drone survey of a deer herd of known size: 78% counted overall, 92% in the evening, 49% in the morning. Same lens and view, same height, twice the speed [4]. **Deer, not people**, so this is borrowed evidence. The survey was in winter with the leaves off, at a site about 60% wooded |
| Chance to spot someone under trees, per pass | 25% | **Our judgement between two findings.** A detector found 50% of people in single thermal images over forest, from only 30 to 35 m up [6]. Thermal cannot see through closed evergreen canopy at all [7]. We use the middle |
| Battery change on the ground | 5 min | **Assumption** |
| Slowing for corners | 3.5 m/s² | **Assumption** |

What this leaves out: wind, rain, false alarms, and the time of day. Thermal
cameras work much worse on sun-warmed ground (that is the 49%). Where cliffs force
the drone higher than 100 m, a real camera would see a wider strip in less
detail. We keep both the same.

## Does a second pass help under trees?

If the drone misses someone under trees, does flying over again give a fresh 25%
chance? If the person was only in shadow or looked away, yes. If the same branches
hide them every time, no. Nobody has measured this, and it matters: TRACE goes back
over likely woods more often than the search patterns do, so the "fresh chance"
view favours it.

So every benchmark run is scored both ways, from the same flights and dice: once
with a fresh chance each pass, and once with one chance per place under trees
(someone who walks on to another spot gets a new one). **We quote the two as a range, never one alone.** This was
decided before the runs on the test parks. TRACE itself
plans with equal belief in both views (`fresh_trees` = 0.5), so going back over the
same trees is worth less to it.

TRACE used to plan as if every pass were a fresh chance. We changed that after
seeing plans for Bear Lake, one of the test parks, where TRACE had no lead when
trees gave one chance only. No benchmark had been run on the test parks with the
new drone settings by then. We fixed the 0.5 before trying it, because we do not know which view is right. On the
training and validation parks, with the corrected tree map and people who may walk
on, it found 1.5 points more people in 3 hours at the strict end (range 0.8 to 2.1)
and no clear difference at the generous end (0.5 points more, range -0.5 to 1.5). See
`results/repeat_trees_training_parks.json`.

## Where the trees are

Trees decide who can be spotted, so the tree map matters. OpenStreetMap missed most of
them in some parks: in the North Cascades it had 8% of the area as forest. We now use the
[ESA WorldCover 2021](https://esa-worldcover.org) satellite map (CC BY 4.0), which has
59% there. A map cell counts as forest when more than half of it is tree cover.

## Bad day, good day

These were fixed before any result was seen.

| | Cautious | Main | Optimistic |
|---|---|---|---|
| Battery, reserve | 20 min, 30% | 25 min, 20% | 30 min, 20% |
| Speed | 5 m/s (DJI's advice for searching [5]) | 10 m/s | 15 m/s (Astro's top speed in position mode [3]) |
| Spotting in the open | 49% | 78% | 92% |
| Spotting under trees | 10% | 25% | 50% |

## Other drones

Many teams fly DJI. The Matrice 4T is rated for 49 minutes at about 9 m/s with no
wind, down to an empty battery [8]. **TRACE's files do not load on DJI drones.**
Its thermal camera would see a narrower strip, about 70 m from 100 m up. To see
what a longer battery changes, set the battery time on the page or in the API.

## What we used before

25 min, 20% reserve, 10 m/s, 4 and 3 m/s: the same as now, as it turned out. The
camera was too generous: a 150 m strip (twice as wide), 85% in the open and 50%
under trees. `results/benchmark_v2.json` used those numbers. Comparing old with new
shows what the assumptions do. It says nothing about TRACE getting better or worse.

## Sources

1. [Freefly: Wiris Pro technical specs](https://docs.freeflysystems.com/ecosystem/payloads/wiris-pro-thermal/technical-specs)
2. [Freefly: Astro specs](https://freeflysystems.com/astro/specs) (39 min, PX4). Mission files: [AMC import and export](https://docs.freeflysystems.com/ecosystem/software/auterion-mission-control/amc-plan/transfer-mission-files)
3. [Freefly: Astro performance](https://docs.freeflysystems.com/astro/other-user-manuals/specs-and-interfaces/performance.md)
4. [Beaver and others 2020, Wildlife Society Bulletin](https://bpb-us-e2.wpmucdn.com/wordpress.auburn.edu/dist/0/141/files/2020/08/2020-WSB-Beaver-et-al.pdf). The 49% is our sum from their densities (44.4 of 90.2 deer per km²)
5. [DJI search and rescue altitude guide](https://enterprise-insights.dji.com/saraltitudeguideresult32) (a different camera; it suggests 70 m for thermal)
6. [Schedl and others 2020, Search and Rescue with Airborne Optical Sectioning](https://arxiv.org/pdf/2009.08835): 50.4% found, but only 25.1% of its alarms were real
7. [Roe deer counts by thermal drone in the Netherlands](https://edepot.wur.nl/661626)
8. [DJI Matrice 4 specs](https://enterprise.dji.com/matrice-4-series/specs?set_region=US)
