"""Run TRACE on your own computer: the web page and the planner behind it.

    python scripts/serve.py

Then open http://localhost:8000 in a browser. Press Ctrl+C here to stop.
"""
import argparse
import json
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import _setup_path  # noqa: F401
from sarplanner.config import REPO_ROOT
from sarplanner.places import PlaceError, make_place
from sarplanner.service import BadRequest, PlanService, demo_request


class Handler(SimpleHTTPRequestHandler):
    service: PlanService
    lock = threading.Lock()  # plan one request at a time
    map_lock = threading.Lock()  # and download one new map at a time

    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(REPO_ROOT / "web"), **k)

    def end_headers(self):
        self.send_header("X-Trace-Server", "1")
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def _json(self, status: int, body: dict):
        data = json.dumps(body, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path not in ("/api/plan", "/api/place"):
            return self._json(404, {"error": "no such address"})
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 < size <= 5_000_000:
                raise BadRequest("the request is empty or too big")
            req = json.loads(self.rfile.read(size))
            t = time.time()
            if self.path == "/api/place":
                return self._place(req)
            with self.lock:
                out = self.service.plan(req)
            print(f"  planned in {time.time() - t:.1f} s")
            self._json(200, out)
        except json.JSONDecodeError:
            self._json(400, {"error": "the request is not valid JSON"})
        except (BadRequest, PlaceError) as err:
            self._json(400, {"error": str(err)})

    def _place(self, req):
        """The map around any point. The first time, it has to be downloaded."""
        try:
            lat, lon = float(req["lat"]), float(req["lon"])
        except (TypeError, KeyError, ValueError):
            raise BadRequest("a place needs lat and lon") from None
        t = time.time()
        try:
            with self.map_lock:
                page = make_place(lat, lon)
        except PlaceError:
            raise
        except Exception as err:  # a download can fail in many ways; the page needs an answer to all of them
            print(f"  could not make the map: {type(err).__name__}: {err}")
            return self._json(502, {"error": "The map for that spot could not be downloaded. Check the internet connection and try again."})
        print(f"  map ready in {time.time() - t:.1f} s")
        self._json(200, page)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args()
    print("Loading the model and warming up (the first time takes about a minute) ...")
    Handler.service = PlanService()
    Handler.service.plan(demo_request())
    # 127.0.0.1 = only this computer can connect.
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Ready. Open http://localhost:{args.port} in your browser. Ctrl+C stops it.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
