"""Download OpenStreetMap trails, roads, water, buildings and forest for a
bounding box, using the free Overpass API.

We sort OSM features into a few *categories* that matter for search and
rescue:

* ``trail``: footpaths, hiking trails, tracks, bridleways, steps
* ``road``: anything a car can drive on
* ``water``: rivers, streams and lakes (lines and areas)
* ``building``: buildings and shelters
* ``forest``: woods and forest areas

The raw Overpass answer is saved as JSON so you only download once.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import requests

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    # The two machines behind overpass-api.de, tried directly when it is busy.
    "https://lz4.overpass-api.de/api/interpreter",
    "https://z.overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

# Shown when every server fails: how to get the same data by hand.
MANUAL_STEPS = """
You can get the same data by hand in a web browser:
  1. Open https://overpass-turbo.eu
  2. Delete the text on the left and paste in everything from
       {query_file}
  3. Click Run (wait for the map to fill in), then Export > "raw OSM data"
     and click Download.
  4. Save the file as
       {out_path}
  5. Carry on with the next step (build_grid.py or prepare_area.py).
"""

TRAIL_HIGHWAYS = {"path", "footway", "track", "bridleway", "steps", "cycleway", "pedestrian"}
NOT_ROADS = TRAIL_HIGHWAYS | {"proposed", "construction", "abandoned", "platform", "corridor", "elevator"}

CATEGORIES = ("trail", "road", "water", "building", "forest")


def overpass_query(bbox, timeout_s: int = 90) -> str:
    """The Overpass QL query for everything we want inside ``bbox``."""
    w, s, e, n = bbox
    b = f"{s},{w},{n},{e}"  # Overpass wants south,west,north,east
    return f"""
[out:json][timeout:{timeout_s}];
(
  way["highway"]({b});
  way["waterway"]({b});
  way["natural"="water"]({b});
  relation["natural"="water"]({b});
  way["building"]({b});
  way["natural"="wood"]({b});
  way["landuse"="forest"]({b});
  relation["natural"="wood"]({b});
  relation["landuse"="forest"]({b});
);
out geom;
"""


def download_osm(bbox, out_path: str | Path, retries: int = 3) -> Path:
    """Ask Overpass for the area's features and save the raw JSON answer.

    The free Overpass servers are often busy ("at capacity"). We try each
    server in turn and wait longer after every round, as Overpass asks.
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    query = overpass_query(bbox)
    query_file = out_path.with_name("overpass_query.txt")
    query_file.write_text(query.strip() + "\n")
    errors = []
    for attempt in range(retries):
        for url in OVERPASS_URLS:
            try:
                print(f"  asking {url} ...")
                r = requests.post(
                    url,
                    data={"data": query},
                    timeout=180,
                    headers={"User-Agent": "sar-drone-planner/0.1 (ForgeHacks hackathon project)"},
                )
                if r.status_code != 200:
                    hint = r.text.strip().splitlines()[0][:100] if r.text.strip() else ""
                    errors.append(f"{url}: HTTP {r.status_code} {hint}")
                    print(f"    busy or refused (HTTP {r.status_code}) {hint}")
                    continue
                try:
                    data = r.json()
                except ValueError:
                    head = " ".join(r.text.split())[:100]
                    errors.append(f"{url}: not JSON: {head}")
                    print(f"    answered with something that isn't map data: {head!r}")
                    continue
                if "elements" not in data:
                    raise ValueError("answer has no 'elements'")
                if data.get("remark") and "error" in data["remark"].lower():
                    errors.append(f"{url}: {data['remark'][:100]}")
                    print(f"    server error: {data['remark'][:100]}")
                    continue
                out_path.write_text(json.dumps(data))
                print(f"  saved {out_path}  ({len(data.get('elements', []))} OSM features)")
                return out_path
            except (requests.RequestException, ValueError) as err:
                errors.append(f"{url}: {type(err).__name__}: {str(err)[:120]}")
                print(f"    failed ({type(err).__name__}: {str(err)[:120]})")
        if attempt < retries - 1:
            wait = 15 * 2**attempt
            print(f"  all servers busy, waiting {wait} s and trying again ...")
            time.sleep(wait)
    raise RuntimeError(
        "Could not download OpenStreetMap data. The free servers may be busy; "
        "try again in a few minutes.\n  "
        + "\n  ".join(errors[-len(OVERPASS_URLS):])
        + MANUAL_STEPS.format(query_file=query_file.resolve(), out_path=out_path.resolve())
    )


def categorize(tags: dict) -> str | None:
    """Which of our categories an OSM feature belongs to, or None to skip it."""
    hw = tags.get("highway")
    if hw:
        if hw in TRAIL_HIGHWAYS:
            return "trail"
        if hw not in NOT_ROADS:
            return "road"
        return None
    if tags.get("waterway") or tags.get("natural") == "water":
        return "water"
    if tags.get("building"):
        return "building"
    if tags.get("natural") == "wood" or tags.get("landuse") == "forest":
        return "forest"
    return None


def _coords(geometry) -> list[tuple[float, float]]:
    return [(p["lon"], p["lat"]) for p in geometry or [] if p is not None]


def _is_area(tags: dict, coords) -> bool:
    """Closed ways are areas, except roads, trails and streams (which can loop)."""
    closed = len(coords) >= 4 and coords[0] == coords[-1]
    if not closed:
        return False
    if tags.get("highway") and tags.get("area") != "yes":
        return False
    if tags.get("waterway") and tags.get("waterway") not in ("riverbank", "dock"):
        return False
    return True


def parse_osm(data: dict) -> dict[str, list]:
    """Turn a raw Overpass answer into shapely shapes (lon/lat), by category.

    Returns ``{"trail": [LineString, ...], "water": [...], ...}``.
    """
    from shapely.geometry import LineString, Polygon
    from shapely.ops import polygonize, unary_union

    out: dict[str, list] = {c: [] for c in CATEGORIES}
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        cat = categorize(tags)
        if cat is None:
            continue
        if el["type"] == "way":
            coords = _coords(el.get("geometry"))
            if len(coords) < 2:
                continue
            if _is_area(tags, coords):
                poly = Polygon(coords)
                if not poly.is_valid:
                    poly = poly.buffer(0)
                if not poly.is_empty:
                    out[cat].append(poly)
            else:
                out[cat].append(LineString(coords))
        elif el["type"] == "relation":
            # Multipolygons: join the "outer" pieces into areas and cut out
            # the "inner" holes (islands in a lake, clearings in a forest).
            outers, inners = [], []
            for m in el.get("members", []):
                coords = _coords(m.get("geometry"))
                if len(coords) < 2:
                    continue
                (inners if m.get("role") == "inner" else outers).append(LineString(coords))
            if not outers:
                continue
            shape = unary_union(list(polygonize(outers)))
            if inners:
                holes = unary_union(list(polygonize(inners)))
                shape = shape.difference(holes)
            if not shape.is_empty:
                out[cat].append(shape)
    return out


def load_osm_features(path: str | Path) -> dict[str, list]:
    return parse_osm(json.loads(Path(path).read_text()))
