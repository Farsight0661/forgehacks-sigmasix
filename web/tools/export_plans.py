"""Save a few plans from the trained model, so the page can show real ones with no server.

    python web/tools/export_plans.py

Writes web/data/plans/*.json, in the shape of docs/API.md without `updates`, plus index.json.
web/data/plan.json (1 drone, hiker, 3 hours) is made by scripts/plan_search.py.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from sarplanner.service import PlanService, demo_request  # noqa: E402

OUT = ROOT / "web/data/plans"


def main():
    base = demo_request()
    cases = [{"subject": s, "hours_missing": h} for s in ("hiker", "child", "elderly") for h in (1, 3, 6)]
    cases = [c for c in cases if c != {"subject": "hiker", "hours_missing": 3}]
    cases += [{"subject": "hiker", "hours_missing": 3, "drones": n} for n in (2, 3, 4)]
    service = PlanService()
    OUT.mkdir(parents=True, exist_ok=True)
    index = [{"file": "data/plan.json", "request": base}]
    for case in cases:
        request = {**base, **case}
        reply = service.plan(request)
        del reply["updates"]
        heat = reply["heatmap"]
        # Three digits are plenty to draw with, and halve the file.
        heat["values"] = [float(f"{v:.2e}") if v > 1e-8 else 0 for v in heat["values"]]
        name = f"{request['subject']}_{request['hours_missing']}h_{request['drones']}drone.json"
        (OUT / name).write_text(json.dumps(reply, separators=(",", ":")))
        index.append({"file": f"data/plans/{name}", "request": request})
        print(name, f"{(OUT / name).stat().st_size / 1e3:.0f} kB")
    (OUT / "index.json").write_text(json.dumps(index, indent=1) + "\n")


if __name__ == "__main__":
    main()
