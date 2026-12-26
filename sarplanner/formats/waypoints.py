"""Read and write the shared *waypoint list* format (a planned flight).

A waypoint list is a JSON file. It holds one or more drones, and each drone
has an ordered list of waypoints. One drone is the normal case; the list of
drones is there so the swarm stretch goal needs no format change.

Every waypoint stores its height two ways:

* ``alt_amsl_m``: metres above mean sea level (what the terrain data uses).
* ``alt_agl_m``: metres above the ground under that point (terrain clearance).

The mission exporter turns these into "metres above the take-off point", which
is what PX4 and QGroundControl expect. The full spec is in
``docs/FILE_FORMATS.md``.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

FORMAT_NAME = "sar-waypoints"
FORMAT_VERSION = 1


@dataclass
class Waypoint:
    lat: float
    lon: float
    alt_amsl_m: float
    alt_agl_m: float
    # Optional: how long to hover here (seconds). 0 means fly straight through.
    hold_s: float = 0.0
    # Optional: arrival time in seconds after launch, battery swaps included.
    t_s: float | None = None
    # Optional: which battery this belongs to (1, 2, ...). A drone that needs
    # several batteries lands at home between them.
    sortie: int = 1


@dataclass
class Home:
    """The take-off and landing spot."""

    lat: float
    lon: float
    alt_amsl_m: float


@dataclass
class DroneRoute:
    drone_id: int
    waypoints: list[Waypoint] = field(default_factory=list)


@dataclass
class Mission:
    area_name: str
    planner: str  # for example "lawnmower" or "likelihood"
    home: Home
    drones: list[DroneRoute]
    cruise_speed_mps: float = 10.0
    # Free-form numbers the planner wants to report, for example
    # {"distance_m": 8123.0, "probability_covered": 0.62}.
    stats: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": FORMAT_NAME,
            "version": FORMAT_VERSION,
            "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "area_name": self.area_name,
            "planner": self.planner,
            "cruise_speed_mps": self.cruise_speed_mps,
            "home": asdict(self.home),
            "drones": [
                {
                    "drone_id": d.drone_id,
                    "waypoints": [asdict(w) for w in d.waypoints],
                }
                for d in self.drones
            ],
            "stats": self.stats,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Mission":
        if data.get("format") != FORMAT_NAME:
            raise WaypointFormatError(f"not a {FORMAT_NAME} file")
        if data.get("version", 0) > FORMAT_VERSION:
            raise WaypointFormatError(
                f"format version {data['version']} is newer than {FORMAT_VERSION}"
            )
        return cls(
            area_name=data.get("area_name", ""),
            planner=data.get("planner", ""),
            cruise_speed_mps=float(data.get("cruise_speed_mps", 10.0)),
            home=Home(**data["home"]),
            drones=[
                DroneRoute(
                    drone_id=int(d["drone_id"]),
                    waypoints=[Waypoint(**w) for w in d["waypoints"]],
                )
                for d in data["drones"]
            ],
            stats=data.get("stats", {}),
        )


class WaypointFormatError(ValueError):
    """Raised when a waypoint file breaks the shared format."""


def validate_mission(m: Mission) -> None:
    if not m.drones:
        raise WaypointFormatError("mission has no drones")
    ids = [d.drone_id for d in m.drones]
    if len(ids) != len(set(ids)):
        raise WaypointFormatError("drone_id values must be unique")
    if m.cruise_speed_mps <= 0:
        raise WaypointFormatError("cruise_speed_mps must be positive")
    for d in m.drones:
        if not d.waypoints:
            raise WaypointFormatError(f"drone {d.drone_id} has no waypoints")
        for i, w in enumerate(d.waypoints):
            if not (-90 <= w.lat <= 90 and -180 <= w.lon <= 180):
                raise WaypointFormatError(f"drone {d.drone_id} waypoint {i}: bad lat/lon")
            if w.alt_agl_m < 0:
                raise WaypointFormatError(
                    f"drone {d.drone_id} waypoint {i}: alt_agl_m is below the ground"
                )


def save_mission(m: Mission, path: str | Path) -> Path:
    validate_mission(m)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(m.to_dict(), indent=2))
    return path


def load_mission(path: str | Path) -> Mission:
    m = Mission.from_dict(json.loads(Path(path).read_text()))
    validate_mission(m)
    return m


def haversine_m(lat1, lon1, lat2, lon2) -> float:
    """Ground distance in metres between two lat/lon points."""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def route_length_m(home: Home, route: DroneRoute, return_home: bool = True) -> float:
    """3D length of a route: home, every waypoint, then back home."""
    pts = [(home.lat, home.lon, home.alt_amsl_m)]
    pts += [(w.lat, w.lon, w.alt_amsl_m) for w in route.waypoints]
    if return_home:
        pts.append(pts[0])
    total = 0.0
    for (a_lat, a_lon, a_alt), (b_lat, b_lon, b_alt) in zip(pts, pts[1:]):
        flat = haversine_m(a_lat, a_lon, b_lat, b_lon)
        total += math.hypot(flat, b_alt - a_alt)
    return total
