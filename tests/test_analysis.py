from datetime import datetime

import numpy as np
from helpers import make_meta

from lapbench.analysis import compute_delta, tag_laps
from lapbench.model import make_session_id

# A lap of 1000 m at a constant 20 m/s, sampled every metre.
DIST = np.linspace(0, 1000, 1001)
TIME = DIST / 20.0


def test_delta_zero_for_same_lap():
    delta = compute_delta(DIST, TIME, DIST, TIME)
    assert np.allclose(delta, 0)


def test_delta_constant_offset():
    # the same lap, but one second lost at 500 m
    slower_time = TIME + (DIST >= 500) * 1.0

    delta = compute_delta(DIST, slower_time, DIST, TIME)

    before = delta[DIST < 480]
    after = delta[DIST > 520]
    assert abs(before).max() < 1e-6
    assert np.allclose(after, 1, atol=1e-3)


def test_delta_handles_stationary_ref():
    # the reference car stands still at 400 m for 50 samples
    to_stop = np.linspace(0, 400, 401)
    stopped = np.full(50, 400.0)
    after_stop = np.linspace(401, 1000, 600)
    ref_dist = np.r_[to_stop, stopped, after_stop]
    ref_time = np.arange(len(ref_dist)) / 20.0

    delta = compute_delta(DIST, TIME, ref_dist, ref_time)

    assert np.isfinite(delta).all()
    assert len(delta) == len(DIST)


def test_delta_handles_reversing_ref():
    # the reference car rolls back from 500 m to 480 m, then drives on
    forward = np.linspace(0, 500, 501)
    back = np.linspace(499, 480, 20)
    forward_again = np.linspace(481, 1000, 520)
    ref_dist = np.r_[forward, back, forward_again]
    ref_time = np.arange(len(ref_dist)) / 20.0

    delta = compute_delta(DIST, TIME, ref_dist, ref_time)

    assert np.isfinite(delta).all()


def _lap_meta(started, lap, ms, **kw):
    """Meta for lap number `lap`, timed at `ms`, of the session started at `started`."""
    return make_meta(
        session_id=make_session_id("ac", started),
        session_started=started,
        lap_number=lap,
        lap_time_ms=ms,
        **kw,
    )


def test_tag_laps():
    first_session = datetime(2026, 10, 19, 10, 0)
    second_session = datetime(2026, 10, 20, 10, 0)

    out_lap = _lap_meta(first_session, 1, 70_000, out_lap=True)
    pb = _lap_meta(first_session, 2, 60_000)
    cut = _lap_meta(first_session, 3, 58_000, valid=False)
    newest_best = _lap_meta(second_session, 2, 61_000)
    other = _lap_meta(second_session, 3, 62_000)
    in_lap = _lap_meta(second_session, 4, 59_000, in_lap=True)

    tags = tag_laps([out_lap, pb, cut, newest_best, other, in_lap])

    # the cut lap and the in lap are faster than pb, but neither counts
    assert tags[pb.id] == ["best"]
    assert tags[cut.id] == ["track limits"]
    assert tags[newest_best.id] == ["session best"]
    assert tags[other.id] == []
    assert tags[out_lap.id] == ["out lap"]
    assert tags[in_lap.id] == ["in lap"]


def test_tag_laps_newest_session_holds_pb():
    first_session = datetime(2026, 10, 19, 10, 0)
    second_session = datetime(2026, 10, 20, 10, 0)
    old = _lap_meta(first_session, 2, 61_000)
    new = _lap_meta(second_session, 2, 60_000)

    tags = tag_laps([old, new])

    assert tags[new.id] == ["best"]
    assert tags[old.id] == []


def test_tag_laps_empty():
    assert tag_laps([]) == {}
