from datetime import datetime

import numpy as np
from helpers import make_meta

from lapbench.analysis import compute_delta, tag_laps
from lapbench.model import make_session_id

D = np.linspace(0, 1000, 1001)
T = D / 20.0


def test_delta_zero_for_same_lap():
    assert np.allclose(compute_delta(D, T, D, T), 0)


def test_delta_constant_offset():
    t2 = T + (D >= 500) * 1.0
    dl = compute_delta(D, t2, D, T)
    assert abs(dl[D < 480]).max() < 1e-6 and np.allclose(dl[D > 520], 1, atol=1e-3)


def test_delta_handles_stationary_ref():
    ref_d = np.r_[np.linspace(0, 400, 401), np.full(50, 400.0), np.linspace(401, 1000, 600)]
    ref_t = np.arange(len(ref_d)) / 20.0
    out = compute_delta(D, T, ref_d, ref_t)
    assert np.isfinite(out).all() and len(out) == len(D)


def test_delta_handles_reversing_ref():
    ref_d = np.r_[np.linspace(0, 500, 501), np.linspace(499, 480, 20), np.linspace(481, 1000, 520)]
    out = compute_delta(D, T, ref_d, np.arange(len(ref_d)) / 20.0)
    assert np.isfinite(out).all()


def _m(started, lap, ms, **kw):
    return make_meta(
        session_id=make_session_id("ac", started),
        session_started=started,
        lap_number=lap,
        lap_time_ms=ms,
        **kw,
    )


def test_tag_laps():
    a, b = datetime(2026, 10, 19, 10, 0), datetime(2026, 10, 20, 10, 0)
    out_lap = _m(a, 1, 70_000, out_lap=True)
    pb = _m(a, 2, 60_000)
    cut = _m(a, 3, 58_000, valid=False)
    newest_best = _m(b, 2, 61_000)
    other = _m(b, 3, 62_000)
    in_lap = _m(b, 4, 59_000, in_lap=True)
    tags = tag_laps([out_lap, pb, cut, newest_best, other, in_lap])
    assert tags[pb.id] == ["best"]
    assert tags[cut.id] == ["track limits"]
    assert tags[newest_best.id] == ["session best"]
    assert tags[other.id] == []
    assert tags[out_lap.id] == ["out lap"] and tags[in_lap.id] == ["in lap"]


def test_tag_laps_newest_session_holds_pb():
    a, b = datetime(2026, 10, 19, 10, 0), datetime(2026, 10, 20, 10, 0)
    old, new = _m(a, 2, 61_000), _m(b, 2, 60_000)
    tags = tag_laps([old, new])
    assert tags[new.id] == ["best"] and tags[old.id] == []


def test_tag_laps_empty():
    assert tag_laps([]) == {}
