"""Quick PNG pictures, so you can check a grid or plan looks right."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draw to files, no window needed
import matplotlib.pyplot as plt
import numpy as np


def _extent(grid):
    return [
        grid.origin_x,
        grid.origin_x + grid.cols * grid.cell_size_m,
        grid.origin_y - grid.rows * grid.cell_size_m,
        grid.origin_y,
    ]


def _hillshade(elev, cell):
    dy, dx = np.gradient(elev, cell)
    slope = np.arctan(np.hypot(dx, dy))
    aspect = np.arctan2(-dx, dy)
    az, alt = np.radians(315), np.radians(45)
    return np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect)


def _base(ax, terrain):
    ext = _extent(terrain)
    ax.imshow(_hillshade(terrain["elevation_m"], terrain.cell_size_m), cmap="gray", extent=ext)
    ax.imshow(terrain["elevation_m"], cmap="terrain", alpha=0.35, extent=ext)
    ax.set_xlabel("metres east (UTM)")
    ax.set_ylabel("metres north (UTM)")
    return ext


def _overlay(ax, mask, color, ext, alpha=0.9):
    rgba = np.zeros(mask.shape + (4,))
    rgba[mask == 1] = matplotlib.colors.to_rgba(color, alpha)
    ax.imshow(rgba, extent=ext)


def preview_terrain(terrain, path: str | Path) -> Path:
    fig, ax = plt.subplots(figsize=(8, 8))
    ext = _base(ax, terrain)
    _overlay(ax, terrain["forest"], "#2e7d32", ext, alpha=0.25)
    _overlay(ax, terrain["water"], "#1e88e5", ext)
    _overlay(ax, terrain["road"], "#e53935", ext)
    _overlay(ax, terrain["trail"], "#fb8c00", ext)
    _overlay(ax, terrain["building"], "#000000", ext)
    ax.set_title(f"{terrain.area_name}: terrain (orange trails, red roads, blue water, green forest)")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return Path(path)


def _lkp_xy(grid, lkp):
    from pyproj import Transformer

    return Transformer.from_crs("EPSG:4326", grid.crs, always_xy=True).transform(*lkp)


def preview_heatmap(terrain, heatmap, path: str | Path, lkp=None) -> Path:
    fig, ax = plt.subplots(figsize=(8, 8))
    ext = _base(ax, terrain)
    im = ax.imshow(heatmap["probability"], cmap="inferno", alpha=0.6, extent=ext)
    fig.colorbar(im, ax=ax, shrink=0.7, label="probability per cell")
    if lkp:
        ax.plot(*_lkp_xy(terrain, lkp), "c*", markersize=16, label="last known point")
        ax.legend(loc="lower right")
    ax.set_title(f"{terrain.area_name}: heat map")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return Path(path)


def preview_mission(terrain, mission, path: str | Path, heatmap=None) -> Path:
    from pyproj import Transformer

    t = Transformer.from_crs("EPSG:4326", terrain.crs, always_xy=True)
    fig, ax = plt.subplots(figsize=(8, 8))
    ext = _base(ax, terrain)
    if heatmap is not None:
        ax.imshow(heatmap["probability"], cmap="inferno", alpha=0.5, extent=ext)
    hx, hy = t.transform(mission.home.lon, mission.home.lat)
    for route in mission.drones:
        xs, ys = t.transform([w.lon for w in route.waypoints], [w.lat for w in route.waypoints])
        ax.plot([hx, *xs, hx], [hy, *ys, hy], "-", linewidth=1.2, label=f"drone {route.drone_id}")
    ax.plot(hx, hy, "ws", markeredgecolor="k", markersize=9, label="home")
    ax.legend(loc="lower right")
    ax.set_title(f"{terrain.area_name}: {mission.planner} plan")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return Path(path)
