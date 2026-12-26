"""Read and write the shared *grid file* format (terrain grids and heat maps).

A grid file is a NumPy ``.npz`` archive. Every 2D array inside it is one
*layer* (elevation, slope, probability, ...). All layers have the same shape
and line up cell for cell. One extra entry, ``_meta``, holds a JSON string that
says where the grid sits on Earth.

The full spec, with examples, is in ``docs/FILE_FORMATS.md``. In short:

* The grid is in a flat, metre-based map projection (UTM). ``crs`` names it.
* Row 0 is the **north** edge, column 0 is the **west** edge.
* Cell ``(row, col)`` has its centre at
  ``x = origin_x + (col + 0.5) * cell_size_m`` and
  ``y = origin_y - (row + 0.5) * cell_size_m``.

Use :func:`save_grid` and :func:`load_grid` rather than calling NumPy
directly, so the checks in :func:`validate_grid` always run.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

FORMAT_NAME = "sar-grid"
FORMAT_VERSION = 1

# The two kinds of grid file the team passes around.
KIND_TERRAIN = "terrain"
KIND_HEATMAP = "heatmap"

# Layers a heat map file must contain.
HEATMAP_LAYER = "probability"


@dataclass
class Grid:
    """A stack of aligned 2D layers plus where they are on Earth."""

    layers: dict[str, np.ndarray]
    crs: str
    origin_x: float
    origin_y: float
    cell_size_m: float
    kind: str = KIND_TERRAIN
    area_name: str = ""
    bbox_lonlat: list[float] = field(default_factory=list)  # [west, south, east, north]
    layer_info: dict[str, dict[str, str]] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)

    # ----- shape helpers -------------------------------------------------
    @property
    def shape(self) -> tuple[int, int]:
        first = next(iter(self.layers.values()))
        return first.shape  # (rows, cols)

    @property
    def rows(self) -> int:
        return self.shape[0]

    @property
    def cols(self) -> int:
        return self.shape[1]

    def __getitem__(self, name: str) -> np.ndarray:
        return self.layers[name]

    # ----- coordinate helpers -------------------------------------------
    def cell_center_xy(self, row, col):
        """Map coordinates (metres, in ``crs``) of a cell's centre."""
        x = self.origin_x + (np.asarray(col) + 0.5) * self.cell_size_m
        y = self.origin_y - (np.asarray(row) + 0.5) * self.cell_size_m
        return x, y

    def xy_to_cell(self, x, y):
        """The (row, col) of the cell that contains map point (x, y)."""
        col = np.floor((np.asarray(x) - self.origin_x) / self.cell_size_m).astype(int)
        row = np.floor((self.origin_y - np.asarray(y)) / self.cell_size_m).astype(int)
        return row, col

    def cell_center_lonlat(self, row, col):
        """Longitude/latitude (WGS84) of a cell's centre."""
        from pyproj import Transformer

        x, y = self.cell_center_xy(row, col)
        t = Transformer.from_crs(self.crs, "EPSG:4326", always_xy=True)
        return t.transform(x, y)

    def lonlat_to_cell(self, lon, lat):
        from pyproj import Transformer

        t = Transformer.from_crs("EPSG:4326", self.crs, always_xy=True)
        x, y = t.transform(lon, lat)
        return self.xy_to_cell(x, y)

    def same_grid_as(self, other: "Grid") -> bool:
        """True if both grids cover exactly the same cells."""
        return (
            self.crs == other.crs
            and self.shape == other.shape
            and np.isclose(self.origin_x, other.origin_x)
            and np.isclose(self.origin_y, other.origin_y)
            and np.isclose(self.cell_size_m, other.cell_size_m)
        )

    def rasterio_transform(self):
        """Affine transform, for tools such as rasterio that want one."""
        from affine import Affine

        return Affine(self.cell_size_m, 0, self.origin_x, 0, -self.cell_size_m, self.origin_y)

    def meta(self) -> dict[str, Any]:
        return {
            "format": FORMAT_NAME,
            "version": FORMAT_VERSION,
            "kind": self.kind,
            "area_name": self.area_name,
            "crs": self.crs,
            "origin_x": float(self.origin_x),
            "origin_y": float(self.origin_y),
            "cell_size_m": float(self.cell_size_m),
            "rows": int(self.rows),
            "cols": int(self.cols),
            "bbox_lonlat": [float(v) for v in self.bbox_lonlat],
            "layers": {
                name: self.layer_info.get(name, {}) for name in self.layers
            },
            "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "extra": self.extra,
        }

    def new_like(self, layers: dict[str, np.ndarray], kind: str, layer_info=None) -> "Grid":
        """A new grid on the same cells as this one (for example, a heat map)."""
        return Grid(
            layers=layers,
            crs=self.crs,
            origin_x=self.origin_x,
            origin_y=self.origin_y,
            cell_size_m=self.cell_size_m,
            kind=kind,
            area_name=self.area_name,
            bbox_lonlat=list(self.bbox_lonlat),
            layer_info=layer_info or {},
        )

    def refine(self, k: int, names) -> "Grid":
        """The layers ``names`` with every cell cut into k x k smaller cells."""
        if k == 1:
            return self
        g = self.new_like({n: np.repeat(np.repeat(self.layers[n], k, 0), k, 1) for n in names}, self.kind)
        g.cell_size_m = self.cell_size_m / k
        return g

    def crop(self, row0: int, col0: int, rows: int, cols: int) -> "Grid":
        """The part of this grid that starts at (row0, col0)."""
        if row0 < 0 or col0 < 0 or row0 + rows > self.rows or col0 + cols > self.cols:
            raise ValueError("crop goes outside the grid")
        return Grid(
            layers={k: v[row0 : row0 + rows, col0 : col0 + cols].copy() for k, v in self.layers.items()},
            crs=self.crs,
            origin_x=self.origin_x + col0 * self.cell_size_m,
            origin_y=self.origin_y - row0 * self.cell_size_m,
            cell_size_m=self.cell_size_m,
            kind=self.kind,
            area_name=self.area_name,
            bbox_lonlat=list(self.bbox_lonlat),
            layer_info=dict(self.layer_info),
            extra=dict(self.extra),
        )


class GridFormatError(ValueError):
    """Raised when a grid file breaks the shared format."""


def validate_grid(grid: Grid) -> None:
    """Raise :class:`GridFormatError` if the grid breaks the format rules."""
    if not grid.layers:
        raise GridFormatError("grid has no layers")
    shape = None
    for name, arr in grid.layers.items():
        if name.startswith("_"):
            raise GridFormatError(f"layer names may not start with '_': {name!r}")
        if arr.ndim != 2:
            raise GridFormatError(f"layer {name!r} is not 2D (shape {arr.shape})")
        if shape is None:
            shape = arr.shape
        elif arr.shape != shape:
            raise GridFormatError(
                f"layer {name!r} has shape {arr.shape}, expected {shape}"
            )
    if grid.cell_size_m <= 0:
        raise GridFormatError("cell_size_m must be positive")
    if grid.kind not in (KIND_TERRAIN, KIND_HEATMAP):
        raise GridFormatError(f"unknown kind {grid.kind!r}")
    if grid.kind == KIND_HEATMAP:
        if HEATMAP_LAYER not in grid.layers:
            raise GridFormatError(f"heat map must have a {HEATMAP_LAYER!r} layer")
        p = grid.layers[HEATMAP_LAYER]
        if np.isnan(p).any():
            raise GridFormatError("probability may not contain NaN (use 0 instead)")
        if (p < 0).any():
            raise GridFormatError("probability may not be negative")
        total = float(p.sum())
        if not np.isclose(total, 1.0, atol=1e-3):
            raise GridFormatError(f"probability must sum to 1, got {total:.4f}")


def save_grid(grid: Grid, path: str | Path) -> Path:
    """Check the grid, then write it to ``path`` (a ``.npz`` file)."""
    validate_grid(grid)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    arrays = {name: np.asarray(arr) for name, arr in grid.layers.items()}
    arrays["_meta"] = np.array(json.dumps(grid.meta()))
    np.savez_compressed(path, **arrays)
    return path


def load_grid(path: str | Path) -> Grid:
    """Read a grid file written by :func:`save_grid` and check it."""
    with np.load(Path(path), allow_pickle=False) as data:
        if "_meta" not in data:
            raise GridFormatError(f"{path} has no _meta entry; is it a grid file?")
        meta = json.loads(str(data["_meta"]))
        layers = {k: data[k] for k in data.files if k != "_meta"}
    if meta.get("format") != FORMAT_NAME:
        raise GridFormatError(f"{path} is not a {FORMAT_NAME} file")
    if meta.get("version", 0) > FORMAT_VERSION:
        raise GridFormatError(
            f"{path} uses format version {meta['version']}; this code knows {FORMAT_VERSION}"
        )
    grid = Grid(
        layers=layers,
        crs=meta["crs"],
        origin_x=meta["origin_x"],
        origin_y=meta["origin_y"],
        cell_size_m=meta["cell_size_m"],
        kind=meta.get("kind", KIND_TERRAIN),
        area_name=meta.get("area_name", ""),
        bbox_lonlat=meta.get("bbox_lonlat", []),
        layer_info=meta.get("layers", {}),
        extra=meta.get("extra", {}),
    )
    validate_grid(grid)
    return grid


def save_geotiff(grid: Grid, path: str | Path) -> Path:
    """Write every layer as one band of a GeoTIFF, so you can open it in QGIS."""
    import rasterio

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    names = list(grid.layers)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=grid.rows,
        width=grid.cols,
        count=len(names),
        dtype="float32",
        crs=grid.crs,
        transform=grid.rasterio_transform(),
        compress="deflate",
    ) as dst:
        for i, name in enumerate(names, start=1):
            dst.write(grid.layers[name].astype("float32"), i)
            dst.set_band_description(i, name)
    return path
