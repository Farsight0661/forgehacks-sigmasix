"""Search maps for any place: the ready-made parks, or 8 km around any point.

A new place uses the same recipe and cell size as the parks in config/areas.yaml.
Two things differ outside the lower 48 states. Heights come from the Copernicus 30 m
model, which includes treetops. And the likelihood model has only ever learned from,
and been tested in, US parks.

``web_terrain`` makes the file the web page draws (the shape of web/data/terrain.json).
"""

from __future__ import annotations

import base64
import json
import math
import os
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from .config import DATA_DIR, REPO_ROOT, widen_bbox
from .data.build_grid import build_terrain_grid, distance_to, grid_frame, resample_elevation, utm_crs_for
from .data.elevation import download_elevation
from .data.overture import BUCKET, RELEASE, SOURCES, categorize
from .data.worldcover import use_satellite_forest
from .formats import load_grid, save_grid
from .formats.grid import Grid
from .hikers.simulate import lake_mask

HALF_M = 4000  # the search area reaches this far from the chosen point
MARGIN_M = 4000  # and the map this much further, as in scripts/prepare_parks.py
CELL_M = 30.0
WEB_CELL_M = 20.0
WALK_FROM_ROAD_M = 2500  # further than this from a road, launch where the person was last seen

COPERNICUS = "https://copernicus-dem-30m.s3.amazonaws.com/{0}/{0}.tif"
USGS_CREDIT = "Elevation: USGS 3DEP."
COPERNICUS_CREDIT = "Elevation: Copernicus GLO-30, © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA."
MAP_CREDIT = "Trails and water: OpenStreetMap contributors, Overture Maps Foundation."
FOREST_CREDIT = "© ESA WorldCover project 2021, contains modified Copernicus Sentinel data (2021) processed by the ESA WorldCover consortium, CC BY 4.0"


class PlaceError(ValueError):
    """The map can't be made; the message says why, in plain words."""


def place_id(lat: float, lon: float) -> str:
    """A folder name for a point, the same to about 10 m."""
    part = lambda v, plus, minus: f"{plus if v >= 0 else minus}{abs(round(v * 1e4)):07d}"  # noqa: E731
    return f"at_{part(lat, 'n', 's')}_{part(lon, 'e', 'w')}"


# ---------- downloads ----------


def copernicus_tiles(bbox) -> list[str]:
    """Names of the 1 degree tiles that cover a box, each named after its south-west corner."""
    w, s, e, n = bbox
    return [
        f"Copernicus_DSM_COG_10_{'N' if la >= 0 else 'S'}{abs(la):02d}_00_{'E' if lo >= 0 else 'W'}{abs(lo):03d}_00_DEM"
        for la in range(math.floor(s), math.ceil(n)) for lo in range(math.floor(w), math.ceil(e))
    ]


def download_copernicus(bbox, out_path: Path) -> None:
    """Heights for anywhere in the world. Tiles that are all sea don't exist, and count as 0 m."""
    import certifi
    import rasterio
    from rasterio.merge import merge

    pad = 0.005
    box = (bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad)
    with rasterio.Env(
        CURL_CA_BUNDLE=os.environ.get("CURL_CA_BUNDLE", certifi.where()), GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
        GDAL_HTTP_MAX_RETRY="3", GDAL_HTTP_RETRY_DELAY="2",
    ):
        found = []
        try:
            for name in copernicus_tiles(box):
                try:
                    found.append(rasterio.open("/vsicurl/" + COPERNICUS.format(name)))
                except rasterio.errors.RasterioIOError as err:
                    if "404" not in str(err):
                        raise
            if not found:
                raise PlaceError("that spot is in the sea")
            data, transform = merge(found, bounds=box, nodata=0)
        finally:
            for src in found:
                src.close()
    with rasterio.open(
        out_path, "w", driver="GTiff", height=data.shape[1], width=data.shape[2], count=1, dtype="float32",
        crs="EPSG:4326", transform=transform,
    ) as dst:
        dst.write(data[0].astype("float32"), 1)


def download_heights(bbox, out_path: Path) -> str:
    """USGS where it covers the whole box, otherwise Copernicus. Returns the credit line."""
    w, s, e, n = bbox
    if w > -125 and e < -66 and s > 24 and n < 50:
        import rasterio

        try:
            download_elevation(bbox, out_path)
            with rasterio.open(out_path) as src:
                if not np.isnan(src.read(1)).any():
                    return USGS_CREDIT
        except RuntimeError as err:
            print(f"  no USGS heights ({str(err).splitlines()[0]}), trying Copernicus")
    download_copernicus(bbox, out_path)
    return COPERNICUS_CREDIT


def _overture_files(theme: str, bbox) -> list[str] | str:
    """The files that can hold something in the box, from config/overture_files.json
    (made by scripts/index_overture.py). Without an up-to-date list: the whole folder."""
    folder = f"{BUCKET}/{RELEASE}/theme={theme}"
    listed = json.loads((REPO_ROOT / "config" / "overture_files.json").read_text())
    if listed["release"] != RELEASE:
        return folder + "/"
    w, s, e, n = bbox
    return [f"{folder}/{name}" for name, (x0, y0, x1, y1) in listed["files"][theme].items() if x0 < e and x1 > w and y0 < n and y1 > s]


def _features(theme: str, bbox) -> list[dict]:
    """Every map feature of one theme that touches the box, names included."""
    import pyarrow.compute as pc
    import pyarrow.dataset as ds
    import pyarrow.fs as fs

    w, s, e, n = bbox
    b = lambda side: pc.field("bbox", side)  # noqa: E731
    columns = {c: pc.field(c) for c in SOURCES[theme]} | {"name": pc.field("names", "primary")}
    s3 = fs.S3FileSystem(anonymous=True, region="us-west-2")
    files = _overture_files(theme, bbox)
    if not files:
        return []
    table = ds.dataset(files, filesystem=s3, format="parquet").to_table(
        columns=columns, filter=(b("xmin") < e) & (b("xmax") > w) & (b("ymin") < n) & (b("ymax") > s),
    )
    return table.to_pylist()


def download_features(bbox, themes=tuple(SOURCES)) -> list[tuple[str, str | None, str | None, object]]:
    """(category, class, name, shape in lon/lat) for trails, roads, water, buildings and forest."""
    from shapely import force_2d, from_wkb

    out = []
    with ThreadPoolExecutor(len(themes)) as pool:
        for theme, rows in zip(themes, pool.map(lambda t: _features(t, bbox), themes)):
            for row in rows:
                # The parks have no coast, so categorize() skips the sea. Nobody can walk on it here either.
                sea = theme.startswith("base/type=water") and row["subtype"] == "ocean"
                cat = "water" if sea else categorize(theme, row)
                shape = force_2d(from_wkb(row["geometry"])) if cat else None
                if cat and shape.geom_type != "Point" and not shape.is_empty:
                    out.append((cat, row.get("class"), row["name"], shape))
    return out


# ---------- the page's map ----------


def start_points(grid: Grid, near=None) -> tuple[tuple[int, int], tuple[int, int]]:
    """Cells for the last-seen point and the launch point.

    ``near`` is the chosen cell, moved ashore if it is in a lake. Without it: the trail
    cell nearest the middle that is a walk away from roads and buildings.
    """
    lake = lake_mask(grid["water"]) == 1
    middle = np.array(grid.shape) // 2
    road = np.argwhere((grid["road"] == 1) & ~lake)
    ok = ~lake
    if near is None:
        walk = ok & (grid["trail"] == 1) & (grid["dist_road_m"] > 300) & (grid["dist_road_m"] < 1500)
        walk &= distance_to(grid["building"], grid.cell_size_m) > 400
        ok = walk if walk.any() else ok
    land = np.argwhere(ok)
    if not len(land):
        raise PlaceError("that spot is in the sea")
    target = middle if near is None else np.array(near)
    away = ((land - target) ** 2).sum(1)
    if near is not None and away.min() * grid.cell_size_m**2 > 1000**2:
        raise PlaceError("that spot is in open water, more than 1 km from land")
    seen = land[away.argmin()]
    home = seen
    if len(road):
        d = ((road - seen) ** 2).sum(1)
        if d.min() * grid.cell_size_m**2 <= WALK_FROM_ROAD_M**2:
            home = road[d.argmin()]
    return tuple(int(v) for v in seen), tuple(int(v) for v in home)


def web_terrain(name: str, title: str, bbox, dem: Path, features, grid: Grid, credit: str, last_seen=None, home=None) -> dict:
    """The map the page draws: finer heights, plus trails, roads and water as lines."""
    from affine import Affine
    from pyproj import Transformer
    from shapely import transform
    from shapely.geometry import box

    crs, ox, oy, rows, cols = grid_frame(bbox, WEB_CELL_M)
    elev = resample_elevation(dem, crs, Affine(WEB_CELL_M, 0, ox, 0, -WEB_CELL_M, oy), (rows, cols))
    base = min(0.0, math.floor(float(elev.min())))  # below sea level only in a few places
    width, height = cols * WEB_CELL_M, rows * WEB_CELL_M
    fwd = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    inv = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    frame = box(0, 0, width, height)

    def parts(shape, simplify_m, wanted):
        def move(c):
            x, y = fwd.transform(c[:, 0], c[:, 1])
            return np.column_stack([x - ox, oy - y])

        cut = transform(shape, move).buffer(0) if wanted == "Polygon" else transform(shape, move)
        cut = cut.intersection(frame).simplify(simplify_m)
        found = [g for g in getattr(cut, "geoms", [cut]) if g.geom_type == wanted and not g.is_empty]
        return [[[round(x), round(y)] for x, y in (g.exterior if wanted == "Polygon" else g).coords] for g in found]

    lines = {"trail": [], "road": [], "water": []}
    lakes = []
    for cat, _, label, shape in features:
        if cat not in lines:
            continue
        if shape.geom_type.endswith("Polygon"):
            if cat == "water":
                lakes += [{"name": label, "ring": ring} for ring in parts(shape, 4, "Polygon")]
        else:
            lines[cat] += parts(shape, 6, "LineString")

    def corners(x0, y0, w, h):
        at = {"nw": (0, 0), "ne": (w, 0), "sw": (0, h), "se": (w, h)}
        return {k: [round(v, 6) for v in inv.transform(x0 + x, y0 - y)] for k, (x, y) in at.items()}

    def local(cell):
        x, y = grid.cell_center_xy(*cell)
        return [round(float(x) - ox, 1), round(oy - float(y), 1)]

    seen, launch = start_points(grid, last_seen)
    return {
        "format": "trace-terrain", "version": 1, "id": name, "area_name": title,
        "rows": rows, "cols": cols, "cell_size_m": WEB_CELL_M, "corners": corners(ox, oy, width, height),
        "last_seen": local(seen), "home": local(home or launch),
        "elevation_base_m": base,
        "elevation_dm_b64": base64.b64encode(np.round((elev - base) * 10).astype("<u2").tobytes()).decode(),
        "trails": lines["trail"], "roads": lines["road"], "streams": lines["water"], "lakes": lakes,
        "forest": {
            "rows": grid.rows, "cols": grid.cols, "credit": FOREST_CREDIT,
            "corners": corners(grid.origin_x, grid.origin_y, grid.cols * grid.cell_size_m, grid.rows * grid.cell_size_m),
            "forest_bits_b64": base64.b64encode(np.packbits(grid["forest"] == 1).tobytes()).decode(),
            # Water too wide to cross, as the planner sees it. Narrow rivers are left out.
            "lake_bits_b64": base64.b64encode(np.packbits(lake_mask(grid["water"]) == 1).tobytes()).decode(),
        },
        "credit": f"{credit} {MAP_CREDIT}",
    }


# ---------- a new place ----------


def _box_around(lat: float, lon: float, half_m: float):
    dy = half_m / 111_200
    dx = half_m / (111_320 * math.cos(math.radians(lat)))
    return lon - dx, lat - dy, lon + dx, lat + dy


def make_place(lat: float, lon: float, root: Path = DATA_DIR / "processed") -> dict:
    """The page's map of about 8 x 8 km around a point, downloading it the first time.

    Also saves terrain.npz, which the planner reads.
    """
    import certifi
    import rasterio

    if not (math.isfinite(lat) and math.isfinite(lon) and abs(lat) <= 75 and abs(lon) <= 179.8):
        raise PlaceError("latitude must be from -75 to 75 and longitude from -179.8 to 179.8")
    name = place_id(lat, lon)
    folder = root / name
    if (folder / "web.json").exists() and (folder / "terrain.npz").exists():
        return json.loads((folder / "web.json").read_text(encoding="utf-8"))
    bbox = _box_around(lat, lon, HALF_M)
    wide_box = widen_bbox(bbox, MARGIN_M)
    # The planner needs one projection for the whole map.
    if utm_crs_for((wide_box[0] + wide_box[2]) / 2, lat) != utm_crs_for((bbox[0] + bbox[2]) / 2, lat):
        raise PlaceError("that spot can't be mapped; try one a little to the side")
    root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(dir=root, prefix="making_"))
    try:
        dem = work / "elevation.tif"
        credit = download_heights(wide_box, dem)  # first, because it is quick and knows where the sea is
        features = download_features(wide_box)
        shapes: dict[str, list] = {}
        for cat, _, _, shape in features:
            shapes.setdefault(cat, []).append(shape)
        wide = build_terrain_grid(wide_box, CELL_M, dem, shapes, name)
        with rasterio.Env(CURL_CA_BUNDLE=os.environ.get("CURL_CA_BUNDLE", certifi.where())):  # as in elevation.py
            use_satellite_forest(wide)
        wide.extra["sources"]["elevation"] = credit
        _, ox, oy, rows, cols = grid_frame(bbox, CELL_M)
        grid = wide.crop(round((wide.origin_y - oy) / CELL_M), round((ox - wide.origin_x) / CELL_M), rows, cols)
        grid.bbox_lonlat = list(bbox)
        near = tuple(int(v) for v in grid.lonlat_to_cell(lon, lat))
        title = f"{abs(lat):.4f}° {'N' if lat >= 0 else 'S'}, {abs(lon):.4f}° {'E' if lon >= 0 else 'W'}"
        page = web_terrain(name, title, bbox, dem, features, grid, credit, last_seen=near)
        save_grid(grid, work / "terrain.npz")
        (work / "web.json").write_text(json.dumps(page, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
        load_grid(work / "terrain.npz")  # a last check that the planner can read it
        folder.mkdir(exist_ok=True)
        for f in ("terrain.npz", "web.json"):
            (work / f).replace(folder / f)
        return page
    finally:
        shutil.rmtree(work, ignore_errors=True)
