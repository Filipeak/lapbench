import numpy as np
import pytest

from lapbench.sources import geometry_provider, live_source
from lapbench.sources.ac.install import find_ac_root
from lapbench.sources.demo import (
    DemoGeometryProvider,
    DemoLiveSource,
    demo_ring_geometry,
    generate_demo_laps,
)
from lapbench.storage import LapStore


def test_demo_ring_geometry_closed_with_edges():
    g = demo_ring_geometry()
    assert g.left is not None and g.right is not None and g.length > 2000
    assert g.center.shape == (2000, 2) and g.name == "Demo Ring"
    width = np.hypot(*(g.left - g.right).T)
    assert np.allclose(width, 12, atol=0.5)


@pytest.fixture(scope="module")
def demo_laps(tmp_path_factory):
    root = tmp_path_factory.mktemp("demo")
    return generate_demo_laps(LapStore(root), laps=3), root


def test_demo_generates_valid_laps(demo_laps):
    laps, root = demo_laps
    assert len(laps) == 3 and all(l.meta.valid and l.meta.source == "demo" for l in laps)
    assert all(not l.meta.out_lap and not l.meta.in_lap for l in laps)
    times = [l.meta.lap_time_ms for l in laps]
    assert len(set(times)) == 3 and all(40_000 < t < 200_000 for t in times)
    assert [m.id for m in LapStore(root).list()] == [l.meta.id for l in laps]
    assert laps[0].meta.car == "demo_car" and laps[0].meta.car_name == "Demo Car"


def test_demo_is_deterministic(tmp_path, demo_laps):
    again = generate_demo_laps(LapStore(tmp_path), laps=3)
    assert [l.meta.lap_time_ms for l in again] == [l.meta.lap_time_ms for l in demo_laps[0]]


def test_demo_channels_plausible(demo_laps):
    ch = demo_laps[0][0].channels
    assert ch["throttle"].min() >= 0 and ch["throttle"].max() <= 1
    assert ch["brake"].min() >= 0 and ch["brake"].max() <= 1 and ch["brake"].max() > 0.5
    assert set(np.unique(ch["gear"])) <= set(range(1, 7)) and len(np.unique(ch["gear"])) >= 3
    assert (ch["speed"] > 0).all() and np.abs(ch["steer"]).max() <= 1
    assert np.abs(ch["steer"]).max() > 0.1


def test_demo_laps_differ_in_line_and_braking(demo_laps):
    a, b = demo_laps[0][0].channels, demo_laps[0][1].channels
    grid = np.linspace(0, a["dist"][-1] * 0.99, 500)
    assert (
        np.abs(
            np.interp(grid, a["dist"], a["speed"]) - np.interp(grid, b["dist"], b["speed"])
        ).max()
        > 3
    )
    assert (
        np.abs(np.interp(grid, a["dist"], a["x"]) - np.interp(grid, b["dist"], b["x"])).max() > 0.5
    )


def test_demo_stays_on_track(demo_laps):
    g = demo_ring_geometry()
    ch = demo_laps[0][0].channels
    pts = np.c_[ch["x"], ch["z"]][::20]
    d = np.min(np.hypot(*(pts[:, None, :] - g.center[None, :, :]).transpose(2, 0, 1)), axis=1)
    assert d.max() < 6


def test_demo_sources_registered():
    import lapbench.sources.demo  # noqa: F401

    assert isinstance(live_source("demo"), DemoLiveSource)
    assert isinstance(geometry_provider("demo"), DemoGeometryProvider)
    assert geometry_provider("demo").get("demo_ring", "").name == "Demo Ring"


@pytest.mark.skipif(find_ac_root() is None, reason="AC not installed")
def test_demo_on_real_track(tmp_path):
    laps = generate_demo_laps(LapStore(tmp_path), laps=1, track="ks_brands_hatch", layout="gp")
    assert (
        len(laps) == 1 and laps[0].meta.track == "ks_brands_hatch" and laps[0].meta.source == "demo"
    )


def test_back_to_back_demo_runs_keep_all_laps(tmp_path):
    store = LapStore(tmp_path)
    from datetime import datetime

    same_second = lambda: datetime(2026, 10, 20, 12, 0, 0)  # noqa: E731
    generate_demo_laps(store, laps=2, now=same_second)
    generate_demo_laps(store, laps=2, seed=5, now=same_second)
    assert len(store.list()) == 4


def test_demo_has_lockups_and_wheelspin(tmp_path):
    laps = generate_demo_laps(LapStore(tmp_path), laps=4)
    locked = spun = False
    for lap in laps:
        ch = lap.channels
        front = np.minimum(ch["wheel_fl"], ch["wheel_fr"]) / ch["speed"]
        rear = np.maximum(ch["wheel_rl"], ch["wheel_rr"]) / ch["speed"]
        locked |= bool(np.any((front < 0.75) & (ch["brake"] > 0.85)))
        spun |= bool(np.any(rear > 1.03))
        steady = (ch["brake"] < 0.05) & (ch["throttle"] < 0.95)
        assert np.median(front[steady]) == pytest.approx(1.0, abs=0.01)
    assert locked and spun


def test_demo_g_forces_follow_steering_and_pedals(demo_laps):
    ch = demo_laps[0][0].channels
    corner = np.abs(ch["steer"]) > 0.05
    assert (
        np.mean(np.sign(ch["g_lat"][corner]) == np.sign(ch["steer"][corner])) > 0.95
    )  # right turn -> + g_lat
    assert (
        np.median(ch["g_lon"][ch["brake"] > 0.5]) < -0.8
        and np.median(ch["g_lon"][ch["throttle"] > 0.9]) > 0
    )
    assert np.abs(ch["g_lat"]).max() < 2.5 and np.abs(ch["g_lon"]).max() < 2.5
