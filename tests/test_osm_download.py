import json

import pytest

from sarplanner.data import osm


class FakeResponse:
    def __init__(self, status, payload=None, text=""):
        self.status_code = status
        self._payload = payload
        self.text = text or (json.dumps(payload) if payload else "")

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


def test_download_tries_next_server(tmp_path, monkeypatch):
    answers = iter([FakeResponse(504, text="Gateway Timeout"), FakeResponse(200, {"elements": [{"type": "way"}]})])
    monkeypatch.setattr(osm.requests, "post", lambda *a, **k: next(answers))
    out = osm.download_osm((-105.7, 40.3, -105.6, 40.4), tmp_path / "osm.json")
    assert json.loads(out.read_text())["elements"] == [{"type": "way"}]
    assert (tmp_path / "overpass_query.txt").exists()


def test_download_gives_manual_steps_when_all_fail(tmp_path, monkeypatch):
    monkeypatch.setattr(osm.requests, "post", lambda *a, **k: FakeResponse(429, text="Too Many Requests"))
    monkeypatch.setattr(osm.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="overpass-turbo.eu"):
        osm.download_osm((-105.7, 40.3, -105.6, 40.4), tmp_path / "osm.json", retries=2)
