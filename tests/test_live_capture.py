"""The AC plugin against real captures (`lapbench ac-probe`): AC 1.16.4, red_bull_rb21_s2, practice. Baku first:

What was driven: the car appears on track, ESC -> return to pits, full steering lock both ways and R / N / 1st in
the pit box, out lap, a lap with an 8 s pause, a clean lap, several front lock-ups. Trimmed to every 4th record
(15 Hz) and the driver name blanked. Baku never reports tyres off track; cuts are covered by Silverstone below.
"""

from pathlib import Path

import numpy as np
import pytest

from lapbench.recorder import LapRecorder
from lapbench.sources.ac import install
from lapbench.sources.ac.ai_file import read_ai_line
from lapbench.sources.ac.mapping import frame_from_pages
from lapbench.sources.ac.probe import read_capture, replay_capture

FIXTURE = Path(__file__).parent / "fixtures" / "ac_baku_rb21.acprobe.gz"


@pytest.fixture(scope="module")
def frames():
    return [
        f
        for f in (frame_from_pages(p, g, s) for _, p, g, s in read_capture(FIXTURE))
        if f is not None
    ]


@pytest.fixture(scope="module")
def laps():
    out = []
    replay_capture(FIXTURE, LapRecorder(out.append, sample_hz=15.0))
    return out


def _arr(frames, name):
    return np.array([getattr(f, name) for f in frames], dtype=float)


def test_session_identity(frames):
    s = frames[-1].session
    assert (s.source, s.track, s.layout, s.car, s.session_type) == (
        "ac",
        "baku_2022",
        "",
        "red_bull_rb21_s2",
        "practice",
    )
    assert abs(frames[-1].track_length - 5940.4) < 1


def test_laps_match_the_game(laps):
    assert [(l.meta.lap_number, l.meta.out_lap, l.meta.valid) for l in laps] == [
        (1, True, True),
        (2, False, True),
        (3, False, True),
    ]
    assert [l.meta.lap_time_ms for l in laps[1:]] == [127_737, 114_606]  # AC's own lap times


def test_out_lap_after_return_to_pits_starts_in_the_box(laps):
    out = laps[0]
    assert (
        out.channels["dist"][0] < 200 and out.channels["speed"][0] < 1
    )  # pit box at 0.0276 of the lap
    assert abs(out.meta.lap_time_ms / 1000 - out.channels["time"][-1]) < 0.05


def test_pause_is_not_lap_time(laps):
    assert abs(laps[1].channels["time"][-1] - 127.737) < 0.1


def test_steering_is_normalised_full_lock(frames):
    steer = _arr(frames, "steer")
    assert steer.min() == -1.0 and steer.max() == 1.0


def test_gear_numbering_reverse_neutral_first(frames):
    box = [f for f in frames if f.in_pit_lane and f.speed < 1]
    assert {-1, 0, 1} <= {f.gear for f in box}
    assert max(f.gear for f in frames) == 8  # 8-speed F1 gearbox


def _wheel_ratios(frames, keep):
    sel = [f for f in frames if f.live and keep(f)]
    return np.array([f.wheel_speeds for f in sel]) / np.array([f.speed for f in sel])[:, None]


def test_wheel_speeds_match_car_speed_on_straights(frames):
    r = _wheel_ratios(frames, lambda f: f.speed > 60 and abs(f.steer) < 0.02 and f.brake < 0.01)
    assert len(r) > 1000
    assert np.all((np.median(r, axis=0) > 0.97) & (np.median(r, axis=0) < 1.03))


def test_front_lockups_show_as_low_wheel_speed(frames):
    r = _wheel_ratios(frames, lambda f: f.speed > 20 and f.brake > 0.8)
    assert (r[:, :2].min(axis=1) < 0.7).sum() >= 10


def test_positions_follow_the_ai_line(frames):
    root = install.find_ac_root()
    ai_path = root and install.track_dir(root, "baku_2022", "") / "ai" / "fast_lane.ai"
    if not ai_path or not ai_path.exists():
        pytest.skip("baku_2022 is not installed here")
    line = read_ai_line(ai_path).points[:, [0, 2]]
    car = np.array([(f.x, f.z) for f in frames if f.live and f.speed > 20])
    d = np.sqrt(((car[:, None, :] - line[None, ::4, :]) ** 2).sum(-1)).min(axis=1)
    assert np.median(d) < 3


# --- Silverstone GP (ks_silverstone/gp), same car: track limits --------------------------------------------------
# Lap 1 begins at the spawn point before the line (not saved), lap 2 has all four wheels off around Village and
# The Loop for ~1.5 s, lap 3 never has more than two wheels off.

SILVERSTONE = Path(__file__).parent / "fixtures" / "ac_silverstone_rb21.acprobe.gz"


@pytest.fixture(scope="module")
def silverstone_frames():
    return [
        f
        for f in (frame_from_pages(p, g, s) for _, p, g, s in read_capture(SILVERSTONE))
        if f is not None
    ]


@pytest.fixture(scope="module")
def silverstone_laps():
    out = []
    replay_capture(SILVERSTONE, LapRecorder(out.append, sample_hz=15.0))
    return out


def test_silverstone_lap_times_and_cuts(silverstone_laps):
    assert [(l.meta.lap_number, l.meta.lap_time_ms, l.meta.valid) for l in silverstone_laps] == [
        (2, 104_270, False),
        (3, 93_297, True),
    ]


def test_off_track_means_three_or_more_wheels_off():
    from lapbench.sources.ac.shm import SPageFilePhysics

    by_count: dict[int, set] = {}
    for _, p, g, s in read_capture(SILVERSTONE):
        f = frame_from_pages(p, g, s)
        if f is not None and f.live:
            by_count.setdefault(SPageFilePhysics.from_buffer_copy(p).numberOfTyresOut, set()).add(
                f.off_track
            )
    assert by_count == {0: {False}, 1: {False}, 2: {False}, 3: {True}, 4: {True}}


def test_silverstone_positions_follow_the_ai_line(silverstone_frames):
    root = install.find_ac_root()
    ai_path = root and install.track_dir(root, "ks_silverstone", "gp") / "ai" / "fast_lane.ai"
    if not ai_path or not ai_path.exists():
        pytest.skip("ks_silverstone is not installed here")
    line = read_ai_line(ai_path).points[:, [0, 2]]
    car = np.array([(f.x, f.z) for f in silverstone_frames if f.live and f.speed > 20])
    d = np.sqrt(((car[:, None, :] - line[None, ::4, :]) ** 2).sum(-1)).min(axis=1)
    assert np.median(d) < 3


def test_g_forces_right_hand_corners_positive_braking_negative(silverstone_frames):
    fast = [f for f in silverstone_frames if f.live and f.speed > 100]
    right = np.array([f.g_lat for f in fast if f.steer > 0.1])
    left = np.array([f.g_lat for f in fast if f.steer < -0.1])
    braking = np.array([f.g_lon for f in fast if f.brake > 0.8])
    assert np.median(right) > 1.5 and np.median(left) < -1.5 and np.median(braking) < -2.5
