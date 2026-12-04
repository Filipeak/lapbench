import json

import numpy as np
import pytest

from lapbench.__main__ import main
from lapbench.server import create_app
from lapbench.sources.base import TrackGeometry
from lapbench.sources.demo import DemoGeometryProvider, generate_demo_laps
from lapbench.storage import LapStore

Q = "source=demo&track=demo_ring&layout=&car=demo_car"


@pytest.fixture(scope="module")
def demo_root(tmp_path_factory):
    root = tmp_path_factory.mktemp("srv")
    generate_demo_laps(LapStore(root), laps=2)
    return root


@pytest.fixture
def client(demo_root):
    return create_app(LapStore(demo_root)).test_client()


def strict(resp):
    def no_nan(token):
        raise AssertionError(f"non-finite value {token} in JSON")

    return json.loads(resp.data, parse_constant=no_nan)


def test_tracks_endpoint(client):
    (t,) = strict(client.get("/api/tracks"))
    assert (t["source"], t["track"], t["layout"], t["track_name"], t["laps"]) == (
        "demo",
        "demo_ring",
        "",
        "Demo Ring",
        2,
    )
    assert (
        t["cars"] == [{"car": "demo_car", "car_name": "Demo Car", "laps": 2}] and t["last_recorded"]
    )


def test_laps_endpoint_filters_and_tags(client):
    body = strict(client.get(f"/api/laps?{Q}"))
    assert len(body["sessions"]) == 1 and len(body["laps"]) == 2
    lap = body["laps"][0]
    assert set(lap) >= {
        "id",
        "session_id",
        "session_started",
        "lap_number",
        "lap_time_ms",
        "valid",
        "out_lap",
        "in_lap",
        "tags",
        "track_length",
    }
    assert sum("best" in l["tags"] for l in body["laps"]) == 1
    assert (
        strict(client.get("/api/laps?source=demo&track=demo_ring&layout=&car=other"))["laps"] == []
    )


def test_lap_data_has_channels_and_delta(client):
    a, b = (l["id"] for l in strict(client.get(f"/api/laps?{Q}"))["laps"])
    body = strict(client.get(f"/api/laps/{a}/data?ref={b}"))
    ch = body["channels"]
    assert set(ch) >= {
        "time",
        "dist",
        "speed",
        "throttle",
        "brake",
        "steer",
        "gear",
        "rpm",
        "x",
        "y",
        "z",
        "g_lat",
        "g_lon",
    }
    assert len(body["delta"]) == len(ch["dist"]) and isinstance(ch["gear"][0], int)
    assert strict(client.get(f"/api/laps/{a}/data"))["delta"] is None
    assert strict(client.get(f"/api/laps/{a}/data?ref={a}"))["delta"] is None


def test_lap_data_has_no_nan(client, demo_root, monkeypatch):
    store = LapStore(demo_root)
    lap_id = store.list()[0].id
    original = LapStore.load

    def with_nan(self, i):
        lap = original(self, i)
        lap.channels["speed"] = lap.channels["speed"].copy()
        lap.channels["speed"][5] = np.nan
        return lap

    monkeypatch.setattr(LapStore, "load", with_nan)
    body = strict(client.get(f"/api/laps/{lap_id}/data"))
    assert body["channels"]["speed"][5] is None


def test_unknown_lap_404(client):
    assert client.get("/api/laps/nope/data").status_code == 404
    lap_id = strict(client.get(f"/api/laps?{Q}"))["laps"][0]["id"]
    assert client.get(f"/api/laps/{lap_id}/data?ref=demo-20000101-000000-001").status_code == 404


def test_geometry_endpoint(client):
    g = strict(client.get("/api/geometry?source=demo&track=demo_ring&layout="))
    assert g["name"] == "Demo Ring" and g["length"] > 2000
    assert 100 < len(g["center"]["x"]) <= 1500 and len(g["left"]["x"]) == len(g["center"]["x"])
    assert client.get("/api/geometry?source=demo&track=nowhere&layout=").status_code == 404
    assert client.get("/api/geometry?source=unknown_source&track=x&layout=").status_code == 404


def test_geometry_without_edges(client, monkeypatch):
    centre = np.c_[np.cos(np.linspace(0, 6, 50)), np.sin(np.linspace(0, 6, 50))]
    monkeypatch.setattr(
        DemoGeometryProvider, "get", lambda self, t, l: TrackGeometry(6.0, centre, None, None)
    )
    g = strict(client.get("/api/geometry?source=demo&track=bare&layout="))
    assert g["left"] is None and g["right"] is None and len(g["center"]["z"]) == 50


def test_empty_store_returns_empty_lists(tmp_path):
    c = create_app(LapStore(tmp_path)).test_client()
    assert strict(c.get("/api/tracks")) == []
    assert strict(c.get(f"/api/laps?{Q}")) == {"sessions": [], "laps": []}


def test_index_served(client):
    assert b'id="plots"' in client.get("/").data


def test_cli_import_saves_lap(tmp_path, monkeypatch):
    csv = tmp_path / "lap.csv"
    csv.write_text(
        "time,speed,throttle,brake,steer,gear,rpm,x,y,z\n0,50,1,0,0,2,4000,0,0,0\n"
        "1,50,1,0,0,2,4000,14,0,0\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("lapbench.storage.DATA_DIR", tmp_path / "d")
    assert main(["import", str(csv), "--track", "spa"]) == 0
    (m,) = LapStore(tmp_path / "d").list()
    assert (m.source, m.track) == ("csv", "spa")


def test_tracks_endpoint_has_source_name(client):
    (t,) = strict(client.get("/api/tracks"))
    assert t["source"] == "demo" and t["source_name"] == "Demo"


def test_lap_data_only_present_channels(tmp_path):
    from helpers import make_meta

    from lapbench.model import REQUIRED_CHANNELS, Lap

    store = LapStore(tmp_path)
    lap = Lap(make_meta(), {k: np.linspace(0, 1, 30) for k in REQUIRED_CHANNELS})
    store.save(lap)
    c = create_app(store).test_client()
    assert set(strict(c.get(f"/api/laps/{lap.meta.id}/data"))["channels"]) == set(REQUIRED_CHANNELS)


def test_demo_plugin_command_saves_laps(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("lapbench.storage.DATA_DIR", tmp_path)
    assert main(["demo", "--laps", "1"]) == 0
    assert len(LapStore(tmp_path).list()) == 1 and "1 demo laps saved" in capsys.readouterr().out


def test_cli_import_never_overwrites_an_earlier_import(tmp_path, monkeypatch):
    import os

    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    for p in (a, b):
        p.write_text("time,speed,x,z\n0,50,0,0\n1,50,14,0\n", encoding="utf-8")
        os.utime(p, (1_790_000_000, 1_790_000_000))  # exported in the same second
    monkeypatch.setattr("lapbench.storage.DATA_DIR", tmp_path / "d")
    assert main(["import", str(a)]) == 0 and main(["import", str(b)]) == 0
    assert len(LapStore(tmp_path / "d").list()) == 2


def test_corners_endpoint_finds_corners_in_the_laps(client):
    body = strict(client.get(f"/api/corners?{Q}"))
    laps = strict(client.get(f"/api/laps?{Q}"))["laps"]
    n = len(body["corners"])
    assert body["kind"] == "detected" and n >= 3
    first, last = body["corners"][0], body["corners"][-1]
    assert set(first) >= {"name", "start", "end", "straight", "x", "z"} and first["start"] == 0
    assert last["end"] == pytest.approx(body["length"], abs=0.1)
    assert set(body["laps"]) == {l["id"] for l in laps} and all(
        len(r) == n for r in body["laps"].values()
    )
    best = next(l for l in laps if "best" in l["tags"])
    assert (
        body["best_lap"] == best["id"]
        and body["theoretical_best"] <= best["lap_time_ms"] / 1000 + 0.01
    )
    assert all(b["lap"] in body["laps"] for b in body["best"])


def test_corners_endpoint_uses_the_tracks_named_sections(client, monkeypatch):
    from dataclasses import replace

    from lapbench.sources.base import TrackSection

    real = DemoGeometryProvider.get
    monkeypatch.setattr(
        DemoGeometryProvider,
        "get",
        lambda self, t, l: replace(
            real(self, t, l),
            sections=(TrackSection("A", 0.1, 0.3), TrackSection("Back Straight", 0.5, 0.8)),
        ),
    )
    body = strict(client.get(f"/api/corners?{Q}"))
    assert body["kind"] == "sections" and [c["name"] for c in body["corners"]] == [
        "A",
        "Back Straight",
    ]
    assert [c["straight"] for c in body["corners"]] == [False, True]


def test_corners_endpoint_404_without_laps(client):
    assert client.get("/api/corners?source=demo&track=nowhere&layout=&car=x").status_code == 404
