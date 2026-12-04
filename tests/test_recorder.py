import dataclasses
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
from helpers import record, synthetic_frames

from lapbench.analysis import integrate_distance, lap_distance
from lapbench.recorder import LapRecorder
from lapbench.sources import importer_for, register_importer
from lapbench.sources.base import Frame, SessionKey
from lapbench.storage import LapStore


def test_records_complete_laps_only():
    # Line crossings at 1, 2 and 3; the lap still open at the end is not saved.
    laps = record(start_pos=0.3, laps=3.1)

    assert [lap.meta.lap_number for lap in laps] == [2, 3]


def test_lap_time_uses_official_time():
    lap = record(laps=1.2, last_lap_delay=0.3)[0]

    assert lap.meta.lap_time_ms == 60_000
    assert abs(lap.channels["time"][-1] - 60.0) < 0.02


def test_meta_from_session_and_settings():
    meta = record(laps=1.2)[0].meta

    assert meta.source == "test"
    assert meta.track == "t"
    assert meta.car == "c"
    assert meta.sample_hz == 60.0
    assert meta.track_length == 1000.0
    assert meta.session_id == "test-20261020-140000"
    assert meta.valid
    assert not meta.out_lap
    assert not meta.in_lap


def test_out_lap_from_pits():
    laps = record(start_pos=0.05, laps=2.2, pit=(0.0, 0.1))
    first = laps[0].meta
    second = laps[1].meta

    assert first.lap_number == 1
    assert first.out_lap
    assert first.valid
    assert not second.out_lap


def test_fragment_from_pit_box_before_line_is_dropped():
    laps = record(start_pos=0.97, laps=1.2, pit=(0.9, 1.08))

    assert [lap.meta.lap_number for lap in laps] == [2]
    assert laps[0].meta.out_lap


def test_in_lap_flag():
    lap = record(laps=1.2, pit=(1.7, 1.99))[0]

    assert lap.meta.in_lap
    assert not lap.meta.out_lap


def test_off_track_marks_invalid():
    lap = record(laps=1.2, off_track_at=1.4)[0]

    assert not lap.meta.valid


def test_teleport_marks_invalid():
    lap = record(laps=1.2, teleport_at=1.4)[0]

    assert not lap.meta.valid


def test_pause_excluded_from_time():
    lap = record(laps=1.2, pause=(1.5, 20.0))[0]

    assert lap.meta.lap_time_ms == 60_000
    assert abs(lap.channels["time"][-1] - 60.0) < 0.1


def test_game_gone_discards_open_lap():
    # Lap 2 completes; lap 3 is interrupted by the game closing.
    laps = record(laps=2.8, gone=(2.5, 3.0))

    assert [lap.meta.lap_number for lap in laps] == [2]


def test_session_restart_starts_new_session():
    laps = record(laps=2.7, restart_at=2.5)

    assert [lap.meta.lap_number for lap in laps] == [2, 2]

    session_ids = {lap.meta.session_id for lap in laps}
    assert len(session_ids) == 2


@pytest.mark.parametrize("skew", [2, -2])
def test_distance_monotonic_and_wrapped(skew):
    dist = record(laps=1.2, skew=skew)[0].channels["dist"]

    assert np.all(np.diff(dist) >= 0)
    assert dist[0] < 5
    assert dist[-1] > 995


def test_track_length_missing_integrates_speed():
    lap = record(laps=1.2, track_length=None)[0]

    assert abs(lap.channels["dist"][-1] - 1000.0) < 20
    assert lap.meta.track_length is not None


def test_lap_distance_unwraps_both_ends():
    # The samples start just before the line and end just after it.
    before_line = [0.999, 0.9995]
    around_the_lap = np.linspace(0.0, 1.0, 50)[1:-1]
    after_line = [0.0005, 0.001]
    norm_pos = np.r_[before_line, around_the_lap, after_line]

    dist = lap_distance(norm_pos, 1000.0)

    assert dist[0] == 0
    assert dist[-1] == 1000.0
    assert np.all(np.diff(dist) >= 0)


def test_integrate_distance():
    time_s = np.linspace(0, 10, 101)
    # 36 km/h is 10 m/s, so 10 s covers 100 m.
    speed = np.full(101, 36.0)

    dist = integrate_distance(speed, time_s)

    assert np.isclose(dist[-1], 100.0)


class FakeImporter:
    name = "fake"
    extensions = (".fake",)

    def load(self, path, **meta):
        return []


def test_registry_roundtrip():
    register_importer(FakeImporter())

    assert importer_for(Path("x.fake")).name == "fake"
    with pytest.raises(ValueError):
        importer_for(Path("x.nope"))


def _frozen_now():
    """A recorder clock stuck at one moment, so every session starts in the same second."""
    return datetime(2026, 10, 20, 12, 0, 0)


def test_recorders_sharing_a_store_never_collide(tmp_path):
    store = LapStore(tmp_path)

    for _ in range(2):
        recorder = LapRecorder(store.save, now=_frozen_now, new_session_id=store.new_session_id)
        for frame, t in synthetic_frames(laps=1.2):
            recorder.feed(frame, t)
        recorder.flush()

    assert len(store.list()) == 2


def _record_frames(frames):
    """Feed (frame, time) pairs through a recorder and return the laps it saves."""
    laps = []
    recorder = LapRecorder(laps.append, now=_frozen_now)

    for frame, t in frames:
        recorder.feed(frame, t)
    recorder.flush()

    return laps


def _with_fields(frames, **changes):
    """Copy (frame, time) pairs with `changes` applied to every frame; missing frames stay."""
    changed = []
    for frame, t in frames:
        if frame:
            frame = dataclasses.replace(frame, **changes)
        changed.append((frame, t))
    return changed


def test_optional_channels_absent_are_not_stored():
    bare = _with_fields(
        synthetic_frames(laps=1.2),
        throttle=None,
        brake=None,
        steer=None,
        gear=None,
        rpm=None,
        y=None,
    )

    (lap,) = _record_frames(bare)

    assert set(lap.channels) == {"time", "dist", "speed", "x", "z"}


def test_wheel_speeds_become_four_channels():
    frames = _with_fields(synthetic_frames(laps=1.2), wheel_speeds=(1.0, 2.0, 3.0, 4.0))

    (lap,) = _record_frames(frames)

    # Wheel speeds come in FL, FR, RL, RR order.
    assert np.all(lap.channels["wheel_rl"] == 3.0)
    assert np.all(lap.channels["wheel_fl"] == 1.0)

    plain_lap = _record_frames(synthetic_frames(laps=1.2))[0]
    assert "wheel_fl" not in plain_lap.channels


def test_partially_missing_optional_channel_is_nan():
    frames = list(synthetic_frames(laps=1.2))
    for i in (2000, 2001, 2002):
        frame, t = frames[i]
        frames[i] = (dataclasses.replace(frame, throttle=None), t)

    (lap,) = _record_frames(frames)

    missing = np.isnan(lap.channels["throttle"])
    assert int(missing.sum()) == 3


def _return_to_pits_frames(
    wait_on_track=10.0, box_wait=30.0, hz=60, track_length=1000.0, lap_s=60.0, box=0.03
):
    """Yield (frame, time) pairs shaped like the real AC capture of a return to pits.

    The car appears on track at 0.94, is sent to the pit box (a jump, lap count unchanged, lap
    timer still running), waits there, then drives out and laps once.
    """
    session = SessionKey("test", "t", "", "c")
    radius = track_length / (2 * np.pi)
    dt = 1 / hz
    t = 0.0

    def frame(pos, completed, last_lap_ms, in_pits, speed):
        angle = 2 * np.pi * (pos % 1.0)
        return Frame(
            live=True,
            session=session,
            completed_laps=completed,
            last_lap_ms=last_lap_ms,
            in_pit_lane=in_pits,
            off_track=False,
            norm_pos=pos % 1.0,
            track_length=track_length,
            speed=speed,
            x=radius * np.cos(angle),
            y=0.0,
            z=radius * np.sin(angle),
        )

    # Parked where the car first appears on track.
    for _ in range(int(wait_on_track * hz)):
        t += dt
        yield frame(0.94, 0, None, False, 0.0), t

    # Jumped to the pit box and waiting there.
    for _ in range(int(box_wait * hz)):
        t += dt
        yield frame(box, 0, None, True, 0.0), t

    # Out of the box, over the line and a little way into the next lap.
    pos = box
    step = 1 / (lap_s * hz)
    speed_kmh = track_length / lap_s * 3.6
    official = None
    while pos < 1.3:
        t += dt
        pos += step
        if pos >= 1.0 and official is None:
            # AC times the lap from the session start.
            official = round(t * 1000)

        last_lap_ms = official if pos > 1.005 else None
        in_pits = pos < box + 0.05
        yield frame(pos, int(pos), last_lap_ms, in_pits, speed_kmh), t


def test_return_to_pits_restarts_the_lap_as_an_out_lap():
    (lap,) = _record_frames(_return_to_pits_frames())
    meta = lap.meta
    recorded_s = lap.channels["time"][-1]

    assert meta.lap_number == 1
    assert meta.out_lap
    assert meta.valid

    # The lap starts in the pit box, so its time is what the data covers, not AC's timer since
    # the session start: 30 s waiting in the box, then 0.97 of a 60 s lap to the line.
    assert abs(meta.lap_time_ms / 1000 - recorded_s) < 0.05
    assert abs(recorded_s - (30.0 + 0.97 * 60.0)) < 0.2


def test_g_forces_become_two_channels():
    frames = _with_fields(synthetic_frames(laps=1.2), g_lat=1.2, g_lon=-0.5)

    (lap,) = _record_frames(frames)

    assert np.all(lap.channels["g_lat"] == 1.2)
    assert np.all(lap.channels["g_lon"] == -0.5)

    plain_lap = _record_frames(synthetic_frames(laps=1.2))[0]
    assert "g_lat" not in plain_lap.channels
