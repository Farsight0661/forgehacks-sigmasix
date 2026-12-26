"""Checks for the API the web page talks to (docs/API.md)."""

import json
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pytest

from sarplanner.service import BadRequest, PlanService, demo_request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))


@pytest.fixture(scope="module")
def service():
    return PlanService()


@pytest.fixture(scope="module")
def answer(service):
    return service.plan({**demo_request(), "horizon_min": 60})


def test_answer_shape(answer):
    h = answer["heatmap"]
    assert len(h["values"]) == h["rows"] * h["cols"]
    assert sum(h["values"]) == pytest.approx(1, abs=0.01)
    nw, ne, sw = (h["corners"][k] for k in ("nw", "ne", "sw"))  # each is [lon, lat]
    assert nw[1] > sw[1] and nw[0] < ne[0]
    for key in ("smart", "lawnmower", "expanding_square"):
        assert answer[key]["format"] == "sar-waypoints"
        assert all(w["t_s"] is not None for w in answer[key]["drones"][0]["waypoints"])
        both, once = answer[key]["found_by_minute"], answer[key]["found_by_minute_one_chance"]
        assert len(both) == len(once) == len(answer["minutes"]) == 61
        assert all(b <= a for a, b in zip(both, once))
        assert len(answer[key]["found_by_minute_stay_put"]) == len(answer[key]["found_by_minute_stay_put_one_chance"]) == 61
    for u in answer["updates"]:
        assert len(u["values"]) == u["rows"] * u["cols"] and sum(u["values"]) == pytest.approx(1, abs=0.01)
    json.dumps(answer, allow_nan=False)


def test_replanning_avoids_searched_ground(service, answer):
    flown = [{"lat": w["lat"], "lon": w["lon"]} for w in answer["smart"]["drones"][0]["waypoints"] if w["sortie"] == 1]
    again = service.plan({**demo_request(), "horizon_min": 60, "searched": [flown]})
    a, b = np.array(answer["heatmap"]["values"]), np.array(again["heatmap"]["values"])
    assert not np.allclose(a, b)
    first = lambda ans: [(w["lat"], w["lon"]) for w in ans["smart"]["drones"][0]["waypoints"] if w["sortie"] == 1]
    assert first(again) != first(answer)


@pytest.mark.parametrize("change, words", [
    ({"last_seen": {"lat": 10, "lon": 10}}, "outside"), ({"last_seen": None}, "lat and lon"), ({"last_seen": {"lat": float("nan"), "lon": 0}}, "real place"),
    ({"subject": "dog"}, "subject"), ({"hours_missing": 99}, "between"), ({"drones": "x"}, "number"), ({"area": "../secret"}, "unknown"),
])
def test_bad_requests_explain_themselves(service, change, words):
    with pytest.raises(BadRequest, match=words):
        service.plan({**demo_request(), **change})


def test_server(service):
    from serve import Handler

    Handler.service = service
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        r = opener.open(f"{base}/data/plan.json")
        assert r.headers["X-Trace-Server"] == "1"
        body = json.dumps({**demo_request(), "horizon_min": 30}).encode()
        assert "smart" in json.load(opener.open(urllib.request.Request(f"{base}/api/plan", body)))
        with pytest.raises(urllib.error.HTTPError) as err:
            opener.open(urllib.request.Request(f"{base}/api/plan", b'{"subject":"dog"}'))
        assert err.value.code == 400 and "subject" in json.load(err.value)["error"]
    finally:
        server.shutdown()
