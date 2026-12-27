"""Download trails, roads, water, buildings and forest from Overture Maps.

Overture republishes OpenStreetMap features as files on Amazon S3. It is the
same map data ``osm.py`` gets from Overpass, but S3 does not get "too busy", so
this is what ``prepare_area.py`` uses first.

The features are saved as JSON: ``{"trail": ["<WKB hex>", ...], "road": ...}``.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .osm import CATEGORIES, TRAIL_HIGHWAYS

RELEASE = "2026-12-16.0"
BUCKET = "overturemaps-us-west-2/release"

SOURCES = {
    "transportation/type=segment": ["subtype", "class", "geometry"],
    "base/type=water": ["subtype", "class", "geometry"],
    "base/type=land": ["subtype", "class", "geometry"],
    "buildings/type=building": ["class", "geometry"],
}


def categorize(theme: str, row: dict) -> str | None:
    """Which of our categories an Overture feature belongs to, or None."""
    if theme.startswith("transportation"):
        if row["subtype"] != "road":
            return None
        return "trail" if row["class"] in TRAIL_HIGHWAYS else "road"
    if theme.startswith("base/type=water"):
        return None if row["subtype"] in ("spring", "physical", "ocean") else "water"
    if theme.startswith("base/type=land"):
        return "forest" if row["subtype"] == "forest" else None
    return "building"


def _read(theme: str, bbox, release: str) -> list[tuple[str, str]]:
    import pyarrow.compute as pc
    import pyarrow.dataset as ds
    import pyarrow.fs as fs

    w, s, e, n = bbox
    s3 = fs.S3FileSystem(anonymous=True, region="us-west-2")
    data = ds.dataset(f"{BUCKET}/{release}/theme={theme}/", filesystem=s3)
    box = (
        (pc.field("bbox", "xmin") < e)
        & (pc.field("bbox", "xmax") > w)
        & (pc.field("bbox", "ymin") < n)
        & (pc.field("bbox", "ymax") > s)
    )
    table = data.to_table(columns=SOURCES[theme], filter=box)
    out = []
    for row in table.to_pylist():
        cat = categorize(theme, row)
        if cat:
            out.append((cat, row["geometry"].hex()))
    return out


def download_overture(bbox, out_path: str | Path, release: str = RELEASE) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    feats: dict[str, list[str]] = {c: [] for c in CATEGORIES}
    with ThreadPoolExecutor(len(SOURCES)) as pool:
        for rows in pool.map(lambda t: _read(t, bbox, release), SOURCES):
            for cat, wkb in rows:
                feats[cat].append(wkb)
    out_path.write_text(json.dumps(feats))
    print(f"  saved {out_path}  (" + ", ".join(f"{len(v)} {k}" for k, v in feats.items()) + ")")
    return out_path


def load_overture_features(path: str | Path) -> dict[str, list]:
    """Shapes (lon/lat) by category, same layout as ``osm.parse_osm``."""
    from shapely import force_2d, from_wkb

    raw = json.loads(Path(path).read_text())
    out: dict[str, list] = {}
    for cat in CATEGORIES:
        out[cat] = [
            force_2d(g)
            for g in from_wkb([bytes.fromhex(h) for h in raw.get(cat, [])])
            if g.geom_type != "Point" and not g.is_empty
        ]
    return out
