"""Baseline planner: a lawnmower (back-and-forth) sweep over the whole area.

This is what search teams fly today. Our likelihood planner must beat it.
The drone keeps ``agl_m`` metres above the highest ground near each waypoint.
"""

from __future__ import annotations

import numpy as np

from ..formats.grid import Grid
from ..formats.waypoints import DroneRoute, Home, Mission, Waypoint, route_length_m


def _safe_alt_amsl(terrain: Grid, row: int, col: int, agl_m: float, radius_cells: int) -> tuple[float, float]:
    """Altitude that clears the highest ground within ``radius_cells`` of the
    cell. Returns (alt_amsl_m, alt_agl_m above this cell)."""
    elev = terrain["elevation_m"]
    r0, r1 = max(row - radius_cells, 0), min(row + radius_cells + 1, terrain.rows)
    c0, c1 = max(col - radius_cells, 0), min(col + radius_cells + 1, terrain.cols)
    highest = float(elev[r0:r1, c0:c1].max())
    alt_amsl = highest + agl_m
    return alt_amsl, alt_amsl - float(elev[row, col])


def plan_lawnmower(
    terrain: Grid,
    home_lonlat,
    swath_m: float = 150.0,
    agl_m: float = 100.0,
    step_m: float = 150.0,
    cruise_speed_mps: float = 10.0,
) -> Mission:
    """Sweep east-west lines, ``swath_m`` apart, covering the whole grid."""
    cs = terrain.cell_size_m
    line_rows = np.arange(swath_m / 2 / cs, terrain.rows, swath_m / cs).astype(int)
    step_cells = max(int(round(step_m / cs)), 1)
    radius = max(int(round(step_m / 2 / cs)), 1)
    cols = np.arange(0, terrain.cols, step_cells)
    if cols[-1] != terrain.cols - 1:
        cols = np.append(cols, terrain.cols - 1)

    waypoints = []
    for i, row in enumerate(line_rows):
        for col in (cols if i % 2 == 0 else cols[::-1]):
            lon, lat = terrain.cell_center_lonlat(row, col)
            amsl, agl = _safe_alt_amsl(terrain, row, col, agl_m, radius)
            waypoints.append(Waypoint(lat=float(lat), lon=float(lon), alt_amsl_m=round(amsl, 1), alt_agl_m=round(agl, 1)))

    hr, hc = terrain.lonlat_to_cell(*home_lonlat)
    hr, hc = int(np.clip(hr, 0, terrain.rows - 1)), int(np.clip(hc, 0, terrain.cols - 1))
    home = Home(lat=float(home_lonlat[1]), lon=float(home_lonlat[0]), alt_amsl_m=round(float(terrain["elevation_m"][hr, hc]), 1))

    route = DroneRoute(drone_id=1, waypoints=waypoints)
    dist = route_length_m(home, route)
    return Mission(
        area_name=terrain.area_name,
        planner="lawnmower",
        home=home,
        drones=[route],
        cruise_speed_mps=cruise_speed_mps,
        stats={
            "distance_m": round(dist, 1),
            "flight_time_s": round(dist / cruise_speed_mps, 1),
            "swath_m": swath_m,
            "agl_m": agl_m,
        },
    )
