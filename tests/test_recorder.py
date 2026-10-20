from pathlib import Path

import numpy as np
import pytest

from helpers import record
from lapbench.analysis import integrate_distance, lap_distance
from lapbench.sources import importer_for, register_importer


def test_records_complete_laps_only():
    laps = record(start_pos=0.3, laps=3.1)               # crossings at 1, 2, 3; open lap at the end
    assert [l.meta.lap_number for l in laps] == [2, 3]


def test_lap_time_uses_official_time():
    lap = record(laps=1.2, last_lap_delay=0.3)[0]
    assert lap.meta.lap_time_ms == 60_000
    assert abs(lap.channels["time"][-1] - 60.0) < 0.02


def test_meta_from_session_and_settings():
    lap = record(laps=1.2)[0]
    m = lap.meta
    assert (m.source, m.track, m.car, m.sample_hz, m.track_length) == ("test", "t", "c", 60.0, 1000.0)
    assert m.session_id == "test-20261020-140000" and m.valid and not m.out_lap and not m.in_lap


def test_out_lap_from_pits():
    laps = record(start_pos=0.05, laps=2.2, pit=(0.0, 0.1))
    assert laps[0].meta.lap_number == 1 and laps[0].meta.out_lap and laps[0].meta.valid
    assert not laps[1].meta.out_lap


def test_fragment_from_pit_box_before_line_is_dropped():
    laps = record(start_pos=0.97, laps=1.2, pit=(0.9, 1.08))
    assert [l.meta.lap_number for l in laps] == [2] and laps[0].meta.out_lap


def test_in_lap_flag():
    lap = record(laps=1.2, pit=(1.7, 1.99))[0]
    assert lap.meta.in_lap and not lap.meta.out_lap


def test_off_track_marks_invalid():
    assert not record(laps=1.2, off_track_at=1.4)[0].meta.valid


def test_teleport_marks_invalid():
    assert not record(laps=1.2, teleport_at=1.4)[0].meta.valid


def test_pause_excluded_from_time():
    lap = record(laps=1.2, pause=(1.5, 20.0))[0]
    assert lap.meta.lap_time_ms == 60_000
    assert abs(lap.channels["time"][-1] - 60.0) < 0.1


def test_game_gone_discards_open_lap():
    laps = record(laps=2.8, gone=(2.5, 3.0))              # lap 2 done; lap 3 interrupted by the game closing
    assert [l.meta.lap_number for l in laps] == [2]


def test_session_restart_starts_new_session():
    laps = record(laps=2.7, restart_at=2.5)
    assert [l.meta.lap_number for l in laps] == [2, 2]
    assert len({l.meta.session_id for l in laps}) == 2


@pytest.mark.parametrize("skew", [2, -2])
def test_distance_monotonic_and_wrapped(skew):
    d = record(laps=1.2, skew=skew)[0].channels["dist"]
    assert np.all(np.diff(d) >= 0) and d[0] < 5 and d[-1] > 995


def test_track_length_missing_integrates_speed():
    lap = record(laps=1.2, track_length=None)[0]
    assert abs(lap.channels["dist"][-1] - 1000.0) < 20 and lap.meta.track_length is not None


def test_lap_distance_unwraps_both_ends():
    pos = np.r_[0.999, 0.9995, np.linspace(0.0, 1.0, 50)[1:-1], 0.0005, 0.001]
    d = lap_distance(pos, 1000.0)
    assert d[0] == 0 and d[-1] == 1000.0 and np.all(np.diff(d) >= 0)


def test_integrate_distance():
    t = np.linspace(0, 10, 101)
    assert np.isclose(integrate_distance(np.full(101, 36.0), t)[-1], 100.0)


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


def test_recorders_sharing_a_store_never_collide(tmp_path):
    from datetime import datetime

    from helpers import synthetic_frames
    from lapbench.recorder import LapRecorder
    from lapbench.storage import LapStore

    store = LapStore(tmp_path)
    for _ in range(2):
        rec = LapRecorder(store.save, now=lambda: datetime(2026, 10, 20, 12, 0, 0),
                          new_session_id=store.new_session_id)
        for frame, t in synthetic_frames(laps=1.2):
            rec.feed(frame, t)
        rec.flush()
    assert len(store.list()) == 2


def _record_frames(frames):
    from datetime import datetime

    from lapbench.recorder import LapRecorder

    laps = []
    rec = LapRecorder(laps.append, now=lambda: datetime(2026, 10, 20, 12, 0, 0))
    for frame, t in frames:
        rec.feed(frame, t)
    rec.flush()
    return laps


def test_optional_channels_absent_are_not_stored():
    import dataclasses

    from helpers import synthetic_frames

    bare = [(dataclasses.replace(f, throttle=None, brake=None, steer=None, gear=None, rpm=None, y=None)
             if f else f, t) for f, t in synthetic_frames(laps=1.2)]
    (lap,) = _record_frames(bare)
    assert set(lap.channels) == {"time", "dist", "speed", "x", "z"}


def test_wheel_speeds_become_four_channels():
    import dataclasses

    from helpers import synthetic_frames

    frames = [(dataclasses.replace(f, wheel_speeds=(1.0, 2.0, 3.0, 4.0)) if f else f, t)
              for f, t in synthetic_frames(laps=1.2)]
    (lap,) = _record_frames(frames)
    assert np.all(lap.channels["wheel_rl"] == 3.0) and np.all(lap.channels["wheel_fl"] == 1.0)
    assert "wheel_fl" not in _record_frames(synthetic_frames(laps=1.2))[0].channels


def test_partially_missing_optional_channel_is_nan():
    import dataclasses

    from helpers import synthetic_frames

    frames = list(synthetic_frames(laps=1.2))
    for i in (2000, 2001, 2002):
        f, t = frames[i]
        frames[i] = (dataclasses.replace(f, throttle=None), t)
    (lap,) = _record_frames(frames)
    assert int(np.isnan(lap.channels["throttle"]).sum()) == 3
