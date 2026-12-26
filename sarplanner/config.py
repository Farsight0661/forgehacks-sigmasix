"""Load search areas from config/areas.yaml."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
AREAS_FILE = REPO_ROOT / "config" / "areas.yaml"
DATA_DIR = REPO_ROOT / "data"


@dataclass
class Area:
    name: str
    bbox: tuple[float, float, float, float]  # west, south, east, north
    cell_size_m: float = 30.0
    description: str = ""
    last_known_point: tuple[float, float] | None = None  # lon, lat
    home: tuple[float, float] | None = None  # lon, lat
    role: str = ""  # train, validation or test (see config/areas.yaml)

    @property
    def raw_dir(self) -> Path:
        """Downloaded data for this area goes here."""
        return DATA_DIR / "raw" / self.name

    @property
    def processed_dir(self) -> Path:
        """Grids and other outputs for this area go here."""
        return DATA_DIR / "processed" / self.name


def check_bbox(bbox) -> tuple[float, float, float, float]:
    if len(bbox) != 4:
        raise ValueError("bbox needs 4 numbers: west, south, east, north")
    w, s, e, n = (float(v) for v in bbox)
    if not (-180 <= w < e <= 180):
        raise ValueError(f"bbox west ({w}) must be less than east ({e})")
    if not (-90 <= s < n <= 90):
        raise ValueError(f"bbox south ({s}) must be less than north ({n})")
    if (e - w) > 1.0 or (n - s) > 1.0:
        raise ValueError("bbox is bigger than 1 degree; start with a smaller area")
    return w, s, e, n


def load_area(name: str, areas_file: Path = AREAS_FILE) -> Area:
    data = yaml.safe_load(Path(areas_file).read_text()) or {}
    areas = data.get("areas", {})
    if name not in areas:
        known = ", ".join(sorted(areas)) or "(none)"
        raise SystemExit(f"Area {name!r} is not in {areas_file}. Known areas: {known}")
    a = areas[name]
    return Area(
        name=name,
        bbox=check_bbox(a["bbox"]),
        cell_size_m=float(a.get("cell_size_m", 30)),
        description=a.get("description", ""),
        last_known_point=tuple(a["last_known_point"]) if a.get("last_known_point") else None,
        home=tuple(a["home"]) if a.get("home") else None,
        role=a.get("role", ""),
    )


def area_names(role: str | None = None, areas_file: Path = AREAS_FILE) -> list[str]:
    """Names of all areas, or only those with one role (train, validation, test)."""
    areas = (yaml.safe_load(Path(areas_file).read_text()) or {}).get("areas", {})
    return [n for n, a in areas.items() if role is None or a.get("role") == role]


def widen_bbox(bbox, margin_m: float) -> tuple[float, float, float, float]:
    """The same box with ``margin_m`` metres added on every side."""
    w, s, e, n = bbox
    dy = margin_m / 111_200
    dx = margin_m / (111_320 * math.cos(math.radians((s + n) / 2)))
    return w - dx, s - dy, e + dx, n + dy


def area_from_args(args) -> Area:
    """Build an Area from command-line args: either --area NAME or --bbox W S E N."""
    if getattr(args, "bbox", None):
        return Area(
            name=args.name or "custom",
            bbox=check_bbox(args.bbox),
            cell_size_m=float(args.cell_size or 30),
        )
    area = load_area(args.area)
    if getattr(args, "cell_size", None):
        area.cell_size_m = float(args.cell_size)
    return area


def add_area_args(parser) -> None:
    """Add the shared --area / --bbox / --cell-size options to a script."""
    parser.add_argument("--area", default="demo", help="area name from config/areas.yaml (default: demo)")
    parser.add_argument(
        "--bbox",
        nargs=4,
        type=float,
        metavar=("WEST", "SOUTH", "EAST", "NORTH"),
        help="use this bounding box instead of a named area",
    )
    parser.add_argument("--name", help="folder name to use with --bbox (default: custom)")
    parser.add_argument("--cell-size", type=float, help="grid cell size in metres (overrides the config)")
