"""The AC plugin against real captures (`lapbench ac-probe`) of red_bull_rb21_s2 in practice.

Baku first, on AC 1.16.4. What was driven: the car appears on track, ESC -> return to pits, full
steering lock both ways and R / N / 1st in the pit box, out lap, a lap with an 8 s pause, a clean
lap, several front lock-ups. Trimmed to every 4th record (15 Hz) and the driver name blanked. Baku
never reports tyres off track; cuts are covered by Silverstone below.
"""

from pathlib import Path

import numpy as np
import pytest

from lapbench.recorder import LapRecorder
from lapbench.sources.ac import install
from lapbench.sources.ac.ai_file import read_ai_line
from lapbench.sources.ac.mapping import frame_from_pages
from lapbench.sources.ac.probe import read_capture, replay_capture
from lapbench.sources.ac.shm import SPageFilePhysics

FIXTURE = Path(__file__).parent / "fixtures" / "ac_baku_rb21.acprobe.gz"


@pytest.fixture(scope="module")
def frames():
    decoded = []
    for _, physics, graphics, static in read_capture(FIXTURE):
        frame = frame_from_pages(physics, graphics, static)
        if frame is not None:
            decoded.append(frame)
    return decoded


@pytest.fixture(scope="module")
def laps():
    out = []
    replay_capture(FIXTURE, LapRecorder(out.append, sample_hz=15.0))
    return out


def _as_array(frames, name):
    """One Frame attribute across all frames, as a float array."""
    return np.array([getattr(frame, name) for frame in frames], dtype=float)


def _installed_ai_line(track, layout):
    """The track's AI line as (x, z) points; skips the test if the track is not installed."""
    root = install.find_ac_root()
    if not root:
        pytest.skip(f"{track} is not installed here")

    ai_path = install.track_dir(root, track, layout) / "ai" / "fast_lane.ai"
    if not ai_path.exists():
        pytest.skip(f"{track} is not installed here")

    return read_ai_line(ai_path).points[:, [0, 2]]


def test_session_identity(frames):
    last = frames[-1]
    session = last.session

    assert session.source == "ac"
    assert session.track == "baku_2022"
    assert session.layout == ""
    assert session.car == "red_bull_rb21_s2"
    assert session.session_type == "practice"
    assert abs(last.track_length - 5940.4) < 1


def test_laps_match_the_game(laps):
    # (lap number, out lap, valid) for each saved lap
    flags = [(lap.meta.lap_number, lap.meta.out_lap, lap.meta.valid) for lap in laps]
    assert flags == [
        (1, True, True),
        (2, False, True),
        (3, False, True),
    ]

    # AC's own lap times
    lap_times = [lap.meta.lap_time_ms for lap in laps[1:]]
    assert lap_times == [127_737, 114_606]


def test_out_lap_after_return_to_pits_starts_in_the_box(laps):
    out_lap = laps[0]
    dist = out_lap.channels["dist"]
    speed = out_lap.channels["speed"]
    recorded_s = out_lap.channels["time"][-1]

    # The pit box is at 0.0276 of the lap.
    assert dist[0] < 200
    assert speed[0] < 1

    assert abs(out_lap.meta.lap_time_ms / 1000 - recorded_s) < 0.05


def test_pause_is_not_lap_time(laps):
    # Lap 2 had the 8 s pause; its recorded time still matches AC's 127.737 s.
    recorded_s = laps[1].channels["time"][-1]

    assert abs(recorded_s - 127.737) < 0.1


def test_steering_is_normalised_full_lock(frames):
    steer = _as_array(frames, "steer")

    assert steer.min() == -1.0
    assert steer.max() == 1.0


def test_gear_numbering_reverse_neutral_first(frames):
    stopped_in_pits = [frame for frame in frames if frame.in_pit_lane and frame.speed < 1]
    gears_in_box = {frame.gear for frame in stopped_in_pits}
    top_gear = max(frame.gear for frame in frames)

    assert {-1, 0, 1} <= gears_in_box
    # 8-speed F1 gearbox
    assert top_gear == 8


def _wheel_ratios(frames, keep):
    """Each wheel's speed over the car's speed, one row per live frame that passes `keep`."""
    selected = [frame for frame in frames if frame.live and keep(frame)]
    wheel_speeds = np.array([frame.wheel_speeds for frame in selected])
    car_speeds = np.array([frame.speed for frame in selected])
    return wheel_speeds / car_speeds[:, None]


def test_wheel_speeds_match_car_speed_on_straights(frames):
    def on_a_straight(frame):
        return frame.speed > 60 and abs(frame.steer) < 0.02 and frame.brake < 0.01

    ratios = _wheel_ratios(frames, on_a_straight)
    median_per_wheel = np.median(ratios, axis=0)

    assert len(ratios) > 1000
    assert np.all((median_per_wheel > 0.97) & (median_per_wheel < 1.03))


def test_front_lockups_show_as_low_wheel_speed(frames):
    def braking_hard(frame):
        return frame.speed > 20 and frame.brake > 0.8

    ratios = _wheel_ratios(frames, braking_hard)
    # Wheels come in FL, FR, RL, RR order, so the first two are the fronts.
    slowest_front = ratios[:, :2].min(axis=1)

    assert (slowest_front < 0.7).sum() >= 10


def test_positions_follow_the_ai_line(frames):
    ai_line = _installed_ai_line("baku_2022", "")
    line_points = ai_line[::4]
    moving = [frame for frame in frames if frame.live and frame.speed > 20]
    car = np.array([(frame.x, frame.z) for frame in moving])

    offsets = car[:, None, :] - line_points[None, :, :]
    distance_to_line = np.sqrt((offsets**2).sum(-1)).min(axis=1)

    assert np.median(distance_to_line) < 3


# --- Silverstone GP (ks_silverstone/gp), same car: track limits ---------------------------------
# Lap 1 begins at the spawn point before the line (not saved), lap 2 has all four wheels off
# around Village and The Loop for ~1.5 s, lap 3 never has more than two wheels off.

SILVERSTONE = Path(__file__).parent / "fixtures" / "ac_silverstone_rb21.acprobe.gz"


@pytest.fixture(scope="module")
def silverstone_frames():
    decoded = []
    for _, physics, graphics, static in read_capture(SILVERSTONE):
        frame = frame_from_pages(physics, graphics, static)
        if frame is not None:
            decoded.append(frame)
    return decoded


@pytest.fixture(scope="module")
def silverstone_laps():
    out = []
    replay_capture(SILVERSTONE, LapRecorder(out.append, sample_hz=15.0))
    return out


def test_silverstone_lap_times_and_cuts(silverstone_laps):
    # (lap number, lap time, valid) for each saved lap; lap 2 is the one with the cut.
    summary = [
        (lap.meta.lap_number, lap.meta.lap_time_ms, lap.meta.valid) for lap in silverstone_laps
    ]

    assert summary == [
        (2, 104_270, False),
        (3, 93_297, True),
    ]


def test_off_track_means_three_or_more_wheels_off():
    # Every off_track value seen, keyed by the number of tyres out.
    off_track_by_tyres_out: dict[int, set] = {}
    for _, physics, graphics, static in read_capture(SILVERSTONE):
        frame = frame_from_pages(physics, graphics, static)
        if frame is None or not frame.live:
            continue

        tyres_out = SPageFilePhysics.from_buffer_copy(physics).numberOfTyresOut
        off_track_by_tyres_out.setdefault(tyres_out, set()).add(frame.off_track)

    assert off_track_by_tyres_out == {0: {False}, 1: {False}, 2: {False}, 3: {True}, 4: {True}}


def test_silverstone_positions_follow_the_ai_line(silverstone_frames):
    ai_line = _installed_ai_line("ks_silverstone", "gp")
    line_points = ai_line[::4]
    moving = [frame for frame in silverstone_frames if frame.live and frame.speed > 20]
    car = np.array([(frame.x, frame.z) for frame in moving])

    offsets = car[:, None, :] - line_points[None, :, :]
    distance_to_line = np.sqrt((offsets**2).sum(-1)).min(axis=1)

    assert np.median(distance_to_line) < 3


def test_g_forces_right_hand_corners_positive_braking_negative(silverstone_frames):
    fast = [frame for frame in silverstone_frames if frame.live and frame.speed > 100]
    g_lat_turning_right = np.array([frame.g_lat for frame in fast if frame.steer > 0.1])
    g_lat_turning_left = np.array([frame.g_lat for frame in fast if frame.steer < -0.1])
    g_lon_braking = np.array([frame.g_lon for frame in fast if frame.brake > 0.8])

    assert np.median(g_lat_turning_right) > 1.5
    assert np.median(g_lat_turning_left) < -1.5
    assert np.median(g_lon_braking) < -2.5
