"""Save where the woods are, so the side-by-side replay can miss people under trees
as often as the Python benchmark does.

    python web/tools/export_forest.py

Reads models/terrain_demo.npz, the planner's own terrain, and writes web/data/forest.json.
"""
import base64
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def main():
    forest = np.load(ROOT / "models/terrain_demo.npz")["forest"]
    # Same grid as the heat map in plan.json, so the page can reuse its corners.
    corners = json.loads((ROOT / "web/data/plan.json").read_text())["heatmap"]["corners"]
    out = {
        "rows": forest.shape[0],
        "cols": forest.shape[1],
        "corners": corners,
        "forest_bits_b64": base64.b64encode(np.packbits(forest == 1).tobytes()).decode(),
        "credit": "© ESA WorldCover project 2021, contains modified Copernicus Sentinel data (2021) processed by the ESA WorldCover consortium, CC BY 4.0",
    }
    path = ROOT / "web/data/forest.json"
    path.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"{path}: {forest.mean():.0%} woods, {path.stat().st_size / 1e3:.0f} kB")


if __name__ == "__main__":
    main()
