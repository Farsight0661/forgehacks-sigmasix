"""The kinds of lost person we simulate, and the published numbers we aim for.

Every number under ``PUBLISHED`` comes from a real data set of past searches.
Every number under ``SUBJECTS`` is a setting we chose so that the simulated
people end up roughly matching ``PUBLISHED``. They are not measurements.

Sources
* hiker distances, uphill/downhill: ISRID (568 lost hikers) as reported in Doke
  (2012), University of Kansas thesis, hdl.handle.net/1808/10846
* hiker moving time (25% stop at once, 50% by 3 h, 75% by 6 h, 95% by 14 h):
  https://www.lbsar.com/news/how-lost-people-move-statistically-speaking
* dementia distances (0.2 / 0.6 / 1.5 / 5.8 miles): Koester, ICAR 2025 slides
* child distances: Koester (2020), Journal of Search and Rescue 4(1). These are
  for autistic children (n=233), the only child table we could read reliably.
"""

from __future__ import annotations

from dataclasses import dataclass

# Distance from the last-seen point to where people were found, km.
PUBLISHED = {
    "hiker": {"distance_km": {25: 1.1, 50: 3.1, 75: 5.8, 95: 18.3}, "uphill": 0.32, "downhill": 0.52, "same_level": 0.16, "on_linear_feature": 0.42},
    "child": {"distance_km": {25: 0.4, 50: 0.9, 75: 2.3, 95: 8.0}},
    "elderly": {"distance_km": {25: 0.3, 50: 1.0, 75: 2.4, 95: 9.3}},
}

# Ways of moving. Each lost person uses one and sometimes switches.
BEHAVIOURS = ("follow_trail", "straight_line", "downhill_drainage", "head_to_road", "wander")


@dataclass(frozen=True)
class Subject:
    name: str
    label: str
    speed: float  # 1.0 = a fit adult (Tobler's hiking function)
    off_trail: float  # speed multiplier away from trails and roads
    moving_hours: tuple[float, ...]  # moving time at the 0/25/50/75/95/100th percentile
    behaviour_mix: tuple[float, ...]  # same order as BEHAVIOURS, adds up to 1
    stop_at_building: float  # chance of staying put on reaching a building
    stop_at_water: float  # chance per water cell of staying put


SUBJECTS = {
    "hiker": Subject("hiker", "Hiker", 1.30, 0.85, (0.1, 1.2, 3.5, 6.5, 14.0, 20.0), (0.38, 0.22, 0.30, 0.06, 0.04), 0.30, 0.004),
    "child": Subject("child", "Child", 0.70, 0.70, (0.05, 0.6, 1.5, 4.3, 12.0, 15.0), (0.35, 0.15, 0.15, 0.05, 0.30), 0.40, 0.010),
    "elderly": Subject("elderly", "Elderly (dementia)", 0.60, 0.65, (0.05, 0.35, 1.5, 4.5, 14.0, 18.0), (0.30, 0.45, 0.10, 0.02, 0.13), 0.30, 0.008),
}


def get_subject(name: str) -> Subject:
    if name not in SUBJECTS:
        raise ValueError(f"unknown subject {name!r}; choose from {', '.join(SUBJECTS)}")
    return SUBJECTS[name]
