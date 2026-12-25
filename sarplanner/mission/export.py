"""Export a waypoint list as a MAVLink mission.

Two file types, one per drone:

* ``.plan``: QGroundControl's own JSON format. Open it in QGroundControl with
  Plan > Open, then upload to the drone (real or PX4 simulator).
* ``.waypoints``: the older plain-text "QGC WPL 110" format. Mission Planner,
  ArduPilot tools and MAVSDK/pymavlink scripts can read it.

Heights are written relative to the take-off point (MAVLink frame
GLOBAL_RELATIVE_ALT), which works on both PX4 and ArduPilot.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..formats.waypoints import DroneRoute, Home, Mission

# MAVLink command numbers.
MAV_CMD_NAV_WAYPOINT = 16
MAV_CMD_NAV_RETURN_TO_LAUNCH = 20
MAV_CMD_NAV_TAKEOFF = 22
# MAVLink frame numbers.
MAV_FRAME_GLOBAL = 0  # altitude above mean sea level
MAV_FRAME_GLOBAL_RELATIVE_ALT = 3  # altitude above home

TAKEOFF_ALT_M = 30.0


def _items(home: Home, route: DroneRoute):
    """(command, frame, params[4], lat, lon, alt_relative) for each mission item."""
    first_rel = route.waypoints[0].alt_amsl_m - home.alt_amsl_m
    yield MAV_CMD_NAV_TAKEOFF, MAV_FRAME_GLOBAL_RELATIVE_ALT, [0, 0, 0, None], home.lat, home.lon, max(TAKEOFF_ALT_M, first_rel)
    for w in route.waypoints:
        rel = round(w.alt_amsl_m - home.alt_amsl_m, 1)
        yield MAV_CMD_NAV_WAYPOINT, MAV_FRAME_GLOBAL_RELATIVE_ALT, [w.hold_s, 0, 0, None], w.lat, w.lon, rel
    yield MAV_CMD_NAV_RETURN_TO_LAUNCH, MAV_FRAME_GLOBAL_RELATIVE_ALT, [0, 0, 0, 0], 0, 0, 0


def to_qgc_plan(m: Mission, route: DroneRoute) -> dict:
    items = []
    for i, (cmd, frame, p, lat, lon, alt) in enumerate(_items(m.home, route), start=1):
        items.append(
            {
                "type": "SimpleItem",
                "autoContinue": True,
                "command": cmd,
                "doJumpId": i,
                "frame": frame,
                "params": [p[0], p[1], p[2], p[3], lat, lon, alt],
                "Altitude": alt,
                "AltitudeMode": 1,
                "AMSLAltAboveTerrain": None,
            }
        )
    return {
        "fileType": "Plan",
        "version": 1,
        "groundStation": "QGroundControl",
        "mission": {
            "version": 2,
            "firmwareType": 12,  # PX4
            "vehicleType": 2,  # quadcopter
            "cruiseSpeed": m.cruise_speed_mps,
            "hoverSpeed": m.cruise_speed_mps / 2,
            "plannedHomePosition": [m.home.lat, m.home.lon, m.home.alt_amsl_m],
            "items": items,
        },
        "geoFence": {"circles": [], "polygons": [], "version": 2},
        "rallyPoints": {"points": [], "version": 2},
    }


def to_wpl110(m: Mission, route: DroneRoute) -> str:
    lines = ["QGC WPL 110"]
    # Line 0 is always home, in absolute (sea level) altitude.
    lines.append("\t".join(map(str, [0, 1, MAV_FRAME_GLOBAL, MAV_CMD_NAV_WAYPOINT, 0, 0, 0, 0, f"{m.home.lat:.7f}", f"{m.home.lon:.7f}", m.home.alt_amsl_m, 1])))
    for i, (cmd, frame, p, lat, lon, alt) in enumerate(_items(m.home, route), start=1):
        p = [0 if v is None else v for v in p]
        lines.append("\t".join(map(str, [i, 0, frame, cmd, *p, f"{lat:.7f}", f"{lon:.7f}", alt, 1])))
    return "\n".join(lines) + "\n"


def export_mission(m: Mission, out_dir: str | Path, stem: str) -> list[Path]:
    """Write ``<stem>_drone<N>.plan`` and ``.waypoints`` for every drone.

    A route that needs several batteries becomes one file per battery
    (``<stem>_drone<N>_battery<K>.plan``), because the drone lands in between.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for full in m.drones:
        batteries = sorted({w.sortie for w in full.waypoints})
        for k in batteries:
            # Waypoints on the ground are battery swaps; take-off and landing cover them.
            route = DroneRoute(full.drone_id, [w for w in full.waypoints if w.sortie == k and w.alt_agl_m > 1])
            base = out_dir / (f"{stem}_drone{full.drone_id}" + (f"_battery{k}" if len(batteries) > 1 else ""))
            plan = base.with_suffix(".plan")
            plan.write_text(json.dumps(to_qgc_plan(m, route), indent=2))
            wpl = base.with_suffix(".waypoints")
            wpl.write_text(to_wpl110(m, route))
            written += [plan, wpl]
    return written
