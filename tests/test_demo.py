from datetime import datetime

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
    geometry = demo_ring_geometry()

    assert geometry.left is not None
    assert geometry.right is not None
    assert geometry.length > 2000
    assert geometry.center.shape == (2000, 2)
    assert geometry.name == "Demo Ring"

    edge_to_edge = geometry.left - geometry.right
    width = np.hypot(edge_to_edge[:, 0], edge_to_edge[:, 1])
    assert np.allclose(width, 12, atol=0.5)


@pytest.fixture(scope="module")
def demo_laps(tmp_path_factory):
    """Three demo laps saved to a store shared by the module, and that store's root folder."""
    root = tmp_path_factory.mktemp("demo")
    laps = generate_demo_laps(LapStore(root), laps=3)
    return laps, root


def test_demo_generates_valid_laps(demo_laps):
    laps, root = demo_laps

    assert len(laps) == 3
    for lap in laps:
        assert lap.meta.valid
        assert lap.meta.source == "demo"
        assert not lap.meta.out_lap
        assert not lap.meta.in_lap

    lap_times = [lap.meta.lap_time_ms for lap in laps]
    assert len(set(lap_times)) == 3
    assert all(40_000 < lap_time < 200_000 for lap_time in lap_times)

    stored_ids = [meta.id for meta in LapStore(root).list()]
    generated_ids = [lap.meta.id for lap in laps]
    assert stored_ids == generated_ids

    first = laps[0].meta
    assert first.car == "demo_car"
    assert first.car_name == "Demo Car"


def test_demo_is_deterministic(tmp_path, demo_laps):
    first_run, _ = demo_laps

    second_run = generate_demo_laps(LapStore(tmp_path), laps=3)

    first_times = [lap.meta.lap_time_ms for lap in first_run]
    second_times = [lap.meta.lap_time_ms for lap in second_run]
    assert second_times == first_times


def test_demo_channels_plausible(demo_laps):
    laps, _ = demo_laps
    channels = laps[0].channels
    throttle = channels["throttle"]
    brake = channels["brake"]
    gears = np.unique(channels["gear"])
    steer_amount = np.abs(channels["steer"])

    assert throttle.min() >= 0
    assert throttle.max() <= 1

    assert brake.min() >= 0
    assert brake.max() <= 1
    assert brake.max() > 0.5

    assert set(gears) <= set(range(1, 7))
    assert len(gears) >= 3

    assert (channels["speed"] > 0).all()
    assert steer_amount.max() <= 1
    assert steer_amount.max() > 0.1


def test_demo_laps_differ_in_line_and_braking(demo_laps):
    laps, _ = demo_laps
    first = laps[0].channels
    second = laps[1].channels
    grid = np.linspace(0, first["dist"][-1] * 0.99, 500)

    first_speed = np.interp(grid, first["dist"], first["speed"])
    second_speed = np.interp(grid, second["dist"], second["speed"])
    first_x = np.interp(grid, first["dist"], first["x"])
    second_x = np.interp(grid, second["dist"], second["x"])

    assert np.abs(first_speed - second_speed).max() > 3
    assert np.abs(first_x - second_x).max() > 0.5


def test_demo_stays_on_track(demo_laps):
    centre_line = demo_ring_geometry().center
    laps, _ = demo_laps
    channels = laps[0].channels
    car_points = np.c_[channels["x"], channels["z"]][::20]

    offsets = car_points[:, None, :] - centre_line[None, :, :]
    distances = np.hypot(offsets[..., 0], offsets[..., 1])
    distance_to_centre = distances.min(axis=1)

    assert distance_to_centre.max() < 6


def test_demo_sources_registered():
    # Importing the module is what registers the demo sources.
    import lapbench.sources.demo  # noqa: F401

    assert isinstance(live_source("demo"), DemoLiveSource)
    assert isinstance(geometry_provider("demo"), DemoGeometryProvider)

    ring = geometry_provider("demo").get("demo_ring", "")
    assert ring.name == "Demo Ring"


@pytest.mark.skipif(find_ac_root() is None, reason="AC not installed")
def test_demo_on_real_track(tmp_path):
    store = LapStore(tmp_path)

    laps = generate_demo_laps(store, laps=1, track="ks_brands_hatch", layout="gp")

    assert len(laps) == 1
    assert laps[0].meta.track == "ks_brands_hatch"
    assert laps[0].meta.source == "demo"


def test_back_to_back_demo_runs_keep_all_laps(tmp_path):
    store = LapStore(tmp_path)

    def same_second():
        return datetime(2026, 10, 20, 12, 0, 0)

    generate_demo_laps(store, laps=2, now=same_second)
    generate_demo_laps(store, laps=2, seed=5, now=same_second)

    assert len(store.list()) == 4


def test_demo_has_lockups_and_wheelspin(tmp_path):
    laps = generate_demo_laps(LapStore(tmp_path), laps=4)
    locked = False
    spun = False

    for lap in laps:
        channels = lap.channels
        speed = channels["speed"]
        brake = channels["brake"]

        # The slowest front wheel and the fastest rear wheel, relative to the car.
        front = np.minimum(channels["wheel_fl"], channels["wheel_fr"]) / speed
        rear = np.maximum(channels["wheel_rl"], channels["wheel_rr"]) / speed

        front_locked = (front < 0.75) & (brake > 0.85)
        rear_spinning = rear > 1.03
        locked |= bool(np.any(front_locked))
        spun |= bool(np.any(rear_spinning))

        # Off the brakes and short of full throttle, the front wheels roll at car speed.
        steady = (brake < 0.05) & (channels["throttle"] < 0.95)
        assert np.median(front[steady]) == pytest.approx(1.0, abs=0.01)

    assert locked
    assert spun


def test_demo_g_forces_follow_steering_and_pedals(demo_laps):
    laps, _ = demo_laps
    channels = laps[0].channels
    steer = channels["steer"]
    g_lat = channels["g_lat"]
    g_lon = channels["g_lon"]

    # A right turn (positive steer) gives a positive g_lat.
    cornering = np.abs(steer) > 0.05
    same_sign = np.sign(g_lat[cornering]) == np.sign(steer[cornering])
    assert np.mean(same_sign) > 0.95

    braking = channels["brake"] > 0.5
    full_throttle = channels["throttle"] > 0.9
    assert np.median(g_lon[braking]) < -0.8
    assert np.median(g_lon[full_throttle]) > 0

    assert np.abs(g_lat).max() < 2.5
    assert np.abs(g_lon).max() < 2.5
