import json
import os
from dataclasses import replace

import numpy as np
import pytest
from helpers import make_meta

from lapbench.__main__ import main
from lapbench.model import REQUIRED_CHANNELS, Lap
from lapbench.server import create_app
from lapbench.sources.base import TrackGeometry, TrackSection
from lapbench.sources.demo import DemoGeometryProvider, generate_demo_laps
from lapbench.storage import LapStore

DEMO_QUERY = "source=demo&track=demo_ring&layout=&car=demo_car"


@pytest.fixture(scope="module")
def demo_root(tmp_path_factory):
    root = tmp_path_factory.mktemp("srv")
    generate_demo_laps(LapStore(root), laps=2)
    return root


@pytest.fixture
def client(demo_root):
    return create_app(LapStore(demo_root)).test_client()


def strict(resp):
    """Parse a JSON response, failing on NaN or Infinity, which are not valid JSON."""

    def no_nan(token):
        raise AssertionError(f"non-finite value {token} in JSON")

    return json.loads(resp.data, parse_constant=no_nan)


def test_tracks_endpoint(client):
    (track,) = strict(client.get("/api/tracks"))

    assert track["source"] == "demo"
    assert track["track"] == "demo_ring"
    assert track["layout"] == ""
    assert track["track_name"] == "Demo Ring"
    assert track["laps"] == 2
    assert track["cars"] == [{"car": "demo_car", "car_name": "Demo Car", "laps": 2}]
    assert track["last_recorded"]


def test_laps_endpoint_filters_and_tags(client):
    body = strict(client.get(f"/api/laps?{DEMO_QUERY}"))

    assert len(body["sessions"]) == 1
    assert len(body["laps"]) == 2

    first_lap = body["laps"][0]
    assert set(first_lap) >= {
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

    laps_tagged_best = sum("best" in lap["tags"] for lap in body["laps"])
    assert laps_tagged_best == 1

    other_car = strict(client.get("/api/laps?source=demo&track=demo_ring&layout=&car=other"))
    assert other_car["laps"] == []


def test_lap_data_has_channels_and_delta(client):
    laps = strict(client.get(f"/api/laps?{DEMO_QUERY}"))["laps"]
    lap_id, ref_id = (lap["id"] for lap in laps)

    body = strict(client.get(f"/api/laps/{lap_id}/data?ref={ref_id}"))
    channels = body["channels"]

    assert set(channels) >= {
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
    assert len(body["delta"]) == len(channels["dist"])
    assert isinstance(channels["gear"][0], int)

    # No delta without a reference lap, or against the lap itself.
    without_ref = strict(client.get(f"/api/laps/{lap_id}/data"))
    assert without_ref["delta"] is None

    against_itself = strict(client.get(f"/api/laps/{lap_id}/data?ref={lap_id}"))
    assert against_itself["delta"] is None


def test_lap_data_has_no_nan(client, demo_root, monkeypatch):
    store = LapStore(demo_root)
    lap_id = store.list()[0].id
    original_load = LapStore.load

    def load_with_nan(self, requested_id):
        lap = original_load(self, requested_id)
        lap.channels["speed"] = lap.channels["speed"].copy()
        lap.channels["speed"][5] = np.nan
        return lap

    monkeypatch.setattr(LapStore, "load", load_with_nan)

    body = strict(client.get(f"/api/laps/{lap_id}/data"))

    assert body["channels"]["speed"][5] is None


def test_unknown_lap_404(client):
    assert client.get("/api/laps/nope/data").status_code == 404

    lap_id = strict(client.get(f"/api/laps?{DEMO_QUERY}"))["laps"][0]["id"]
    unknown_ref = "demo-20000101-000000-001"
    response = client.get(f"/api/laps/{lap_id}/data?ref={unknown_ref}")
    assert response.status_code == 404


def test_geometry_endpoint(client):
    geometry = strict(client.get("/api/geometry?source=demo&track=demo_ring&layout="))
    centre_x = geometry["center"]["x"]

    assert geometry["name"] == "Demo Ring"
    assert geometry["length"] > 2000
    assert 100 < len(centre_x) <= 1500
    assert len(geometry["left"]["x"]) == len(centre_x)

    unknown_track = client.get("/api/geometry?source=demo&track=nowhere&layout=")
    assert unknown_track.status_code == 404

    unknown_source = client.get("/api/geometry?source=unknown_source&track=x&layout=")
    assert unknown_source.status_code == 404


def test_geometry_without_edges(client, monkeypatch):
    angles = np.linspace(0, 6, 50)
    centre = np.c_[np.cos(angles), np.sin(angles)]

    def get_without_edges(self, track, layout):
        return TrackGeometry(6.0, centre, None, None)

    monkeypatch.setattr(DemoGeometryProvider, "get", get_without_edges)

    geometry = strict(client.get("/api/geometry?source=demo&track=bare&layout="))

    assert geometry["left"] is None
    assert geometry["right"] is None
    assert len(geometry["center"]["z"]) == 50


def test_empty_store_returns_empty_lists(tmp_path):
    empty_client = create_app(LapStore(tmp_path)).test_client()

    assert strict(empty_client.get("/api/tracks")) == []
    assert strict(empty_client.get(f"/api/laps?{DEMO_QUERY}")) == {"sessions": [], "laps": []}


def test_index_served(client):
    page = client.get("/").data

    assert b'id="plots"' in page


def test_cli_import_saves_lap(tmp_path, monkeypatch):
    csv_path = tmp_path / "lap.csv"
    rows = [
        "time,speed,throttle,brake,steer,gear,rpm,x,y,z",
        "0,50,1,0,0,2,4000,0,0,0",
        "1,50,1,0,0,2,4000,14,0,0",
    ]
    csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    data_dir = tmp_path / "d"
    monkeypatch.setattr("lapbench.storage.DATA_DIR", data_dir)

    exit_code = main(["import", str(csv_path), "--track", "spa"])

    assert exit_code == 0
    (meta,) = LapStore(data_dir).list()
    assert meta.source == "csv"
    assert meta.track == "spa"


def test_tracks_endpoint_has_source_name(client):
    (track,) = strict(client.get("/api/tracks"))

    assert track["source"] == "demo"
    assert track["source_name"] == "Demo"


def test_lap_data_only_present_channels(tmp_path):
    store = LapStore(tmp_path)
    channels = {name: np.linspace(0, 1, 30) for name in REQUIRED_CHANNELS}
    lap = Lap(make_meta(), channels)
    store.save(lap)
    store_client = create_app(store).test_client()

    body = strict(store_client.get(f"/api/laps/{lap.meta.id}/data"))

    assert set(body["channels"]) == set(REQUIRED_CHANNELS)


def test_demo_plugin_command_saves_laps(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("lapbench.storage.DATA_DIR", tmp_path)

    exit_code = main(["demo", "--laps", "1"])

    assert exit_code == 0
    assert len(LapStore(tmp_path).list()) == 1
    assert "1 demo laps saved" in capsys.readouterr().out


def test_cli_import_never_overwrites_an_earlier_import(tmp_path, monkeypatch):
    first_csv = tmp_path / "a.csv"
    second_csv = tmp_path / "b.csv"
    rows = ["time,speed,x,z", "0,50,0,0", "1,50,14,0"]
    # Both files were exported in the same second.
    exported_at = 1_790_000_000
    for path in (first_csv, second_csv):
        path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        os.utime(path, (exported_at, exported_at))

    data_dir = tmp_path / "d"
    monkeypatch.setattr("lapbench.storage.DATA_DIR", data_dir)

    assert main(["import", str(first_csv)]) == 0
    assert main(["import", str(second_csv)]) == 0

    assert len(LapStore(data_dir).list()) == 2


def test_corners_endpoint_finds_corners_in_the_laps(client):
    body = strict(client.get(f"/api/corners?{DEMO_QUERY}"))
    laps = strict(client.get(f"/api/laps?{DEMO_QUERY}"))["laps"]
    corners = body["corners"]
    corner_count = len(corners)

    assert body["kind"] == "detected"
    assert corner_count >= 3

    # The corners run from the line to the end of the lap.
    first = corners[0]
    last = corners[-1]
    assert set(first) >= {"name", "start", "end", "straight", "x", "z"}
    assert first["start"] == 0
    assert last["end"] == pytest.approx(body["length"], abs=0.1)

    # One time per corner for every lap.
    lap_ids = {lap["id"] for lap in laps}
    assert set(body["laps"]) == lap_ids
    assert all(len(corner_times) == corner_count for corner_times in body["laps"].values())

    # The best time through each corner, added up, can only match or beat the best lap.
    best_lap = next(lap for lap in laps if "best" in lap["tags"])
    best_lap_s = best_lap["lap_time_ms"] / 1000
    assert body["best_lap"] == best_lap["id"]
    assert body["theoretical_best"] <= best_lap_s + 0.01

    assert all(corner_best["lap"] in body["laps"] for corner_best in body["best"])


def test_corners_endpoint_uses_the_tracks_named_sections(client, monkeypatch):
    real_get = DemoGeometryProvider.get

    def get_with_sections(self, track, layout):
        sections = (TrackSection("A", 0.1, 0.3), TrackSection("Back Straight", 0.5, 0.8))
        return replace(real_get(self, track, layout), sections=sections)

    monkeypatch.setattr(DemoGeometryProvider, "get", get_with_sections)

    body = strict(client.get(f"/api/corners?{DEMO_QUERY}"))
    corners = body["corners"]

    assert body["kind"] == "sections"
    assert [corner["name"] for corner in corners] == ["A", "Back Straight"]
    assert [corner["straight"] for corner in corners] == [False, True]


def test_corners_endpoint_404_without_laps(client):
    response = client.get("/api/corners?source=demo&track=nowhere&layout=&car=x")

    assert response.status_code == 404
