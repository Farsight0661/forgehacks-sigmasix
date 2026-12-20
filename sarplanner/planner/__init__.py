"""Flight path planners (teammate: planner).

``lawnmower.py`` is the baseline: a back-and-forth sweep that treats every
cell the same. The likelihood planner goes in a new module here, reads a
terrain grid + heat map, and writes a waypoint list (docs/FILE_FORMATS.md).
``coverage.py`` scores any plan so the two can be compared fairly.
"""
