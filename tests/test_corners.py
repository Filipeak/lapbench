import numpy as np
import pytest

from lapbench.corners import (
    Split,
    best_per_split,
    corner_metrics,
    detect_splits,
    splits_from_sections,
)
from lapbench.sources.base import TrackSection as S


def spans(splits):
    return [(s.name, round(s.start), round(s.end)) for s in splits]


def contiguous(splits, length):
    return (
        splits[0].start == 0
        and splits[-1].end == pytest.approx(length)
        and all(a.end == b.start for a, b in zip(splits, splits[1:]))
        and all(s.end > s.start for s in splits)
    )


# ---- splits from a track's named sections ----


def test_sections_split_at_the_middle_of_each_gap():
    out = splits_from_sections(
        [S("B", 0.4, 0.5), S("A", 0.1, 0.2), S("Back Straight", 0.6, 0.8)], 1000
    )
    assert spans(out) == [("A", 0, 300), ("B", 300, 550), ("Back Straight", 550, 1000)]
    assert [s.straight for s in out] == [False, False, True]


def test_section_halves_either_side_of_the_line_keep_only_the_part_after_it():
    secs = [
        S("Pit Straight", 0.95, 1.0),
        S("Pit Straight", 0, 0.05),
        S("T1", 0.1, 0.2),
        S("T2", 0.5, 0.6),
    ]
    assert spans(splits_from_sections(secs, 1000)) == [
        ("Pit Straight", 0, 75),
        ("T1", 75, 350),
        ("T2", 350, 1000),
    ]


def test_section_spanning_the_line_keeps_only_the_part_after_it():
    secs = [S("Pit Straight", 0.95, 0.05), S("T1", 0.1, 0.2), S("T2", 0.5, 0.6)]
    assert spans(splits_from_sections(secs, 1000))[0] == ("Pit Straight", 0, 75)


def test_overlapping_sections_still_give_contiguous_splits():
    out = splits_from_sections(
        [S("A", 0.1, 0.9), S("B", 0.2, 0.25), S("C", 0.3, 0.35), S("D", 0.92, 0.95)], 1000
    )
    assert contiguous(out, 1000) and out[0].name == "A" and out[-1].name == "D"


def test_too_few_sections_means_no_splits():
    assert splits_from_sections([S("Only", 0.1, 0.2)], 1000) == []
    assert splits_from_sections([], 1000) == []
    assert splits_from_sections([S("Bad", 0.5, 0.5), S("Worse", 2, 3)], 1000) == []


# ---- splits found in a lap's speed trace ----


def _dips(dist, dips, top=250.0):
    v = np.full_like(dist, top)
    for at, low in dips:
        v -= (top - low) * np.exp(-(((dist - at) / 60) ** 2))
    return v


def test_detect_finds_each_slow_corner_and_splits_at_the_fastest_point_between():
    d = np.arange(0, 2000, 1.0)
    v = _dips(d, [(400, 100), (1100, 150), (1700, 200)]) + 1.5 * np.sin(
        d / 9
    )  # small wiggles are not corners
    out = detect_splits(d, v, 2000)
    assert [s.name for s in out] == ["T1", "T2", "T3"] and contiguous(out, 2000)
    assert (
        550 < out[0].end < 950 and 1250 < out[1].end < 1550
    )  # on the straight between two corners
    assert not any(s.straight for s in out)


def test_detect_splits_where_the_car_is_fastest():
    d = np.arange(0, 2000, 1.0)
    v = np.interp(d, [0, 300, 400, 700, 900, 1000, 2000], [200, 250, 100, 260, 280, 120, 220])
    out = detect_splits(d, v, 2000)
    assert [round(s.end) for s in out[:-1]] == [900]


def test_detect_on_a_flat_out_lap_finds_nothing():
    d = np.arange(0, 2000, 1.0)
    assert detect_splits(d, np.full_like(d, 200.0), 2000) == []


# ---- what happened in each split ----


def _lap(end=1000):
    d = np.arange(0, end + 1, 1.0)
    v = np.interp(d, [0, 400, 500, 700, 1000], [200, 200, 100, 200, 200])
    t = np.concatenate([[0], np.cumsum(np.diff(d) / ((v[1:] + v[:-1]) / 2 / 3.6))])
    brake = ((d >= 380) & (d < 480)).astype(float)
    throttle = np.select([(d >= 380) & (d < 500), (d >= 500) & (d < 560)], [0.0, 0.5], 1.0)
    return {"dist": d, "time": t, "speed": v, "brake": brake, "throttle": throttle}


SPLITS = [Split("S1", 0, 300, True), Split("C", 300, 800, False), Split("S2", 800, 1000, True)]


def test_metrics_for_a_corner():
    ch = _lap()
    s1, c, s2 = corner_metrics(ch, SPLITS)
    t = lambda x: np.interp(x, ch["dist"], ch["time"])
    assert c["time"] == pytest.approx(t(800) - t(300), abs=1e-3)
    assert (c["entry"], c["min"], c["min_at"], c["exit"]) == (200, 100, 500, 200)
    assert (c["brake_at"], c["full_at"]) == (380, 560)
    assert s1["brake_at"] is None and s1["time"] + c["time"] + s2["time"] == pytest.approx(
        ch["time"][-1], abs=2e-3
    )


def test_metrics_without_pedal_channels():
    ch = {k: v for k, v in _lap().items() if k not in ("brake", "throttle")}
    c = corner_metrics(ch, SPLITS)[1]
    assert c["brake_at"] is None and c["full_at"] is None and c["min"] == 100


def test_split_the_lap_never_reached_has_no_metrics():
    assert corner_metrics(_lap(end=600), SPLITS)[2] is None


# ---- best of each split over many laps ----


def _row(t):
    return {
        "time": t,
        "entry": 1,
        "min": 1,
        "min_at": 1,
        "exit": 1,
        "brake_at": None,
        "full_at": None,
    }


def test_best_per_split_uses_only_clean_laps():
    rows = {"a": [_row(10), _row(20)], "b": [_row(11), _row(18)], "cut": [_row(5), _row(5)]}
    best, theoretical = best_per_split(rows, clean={"a", "b"})
    assert [b["lap"] for b in best] == ["a", "b"] and theoretical == pytest.approx(28)


def test_best_per_split_without_clean_laps():
    best, theoretical = best_per_split({"cut": [_row(5), None]}, clean=set())
    assert best == [None, None] and theoretical is None


def test_brake_point_is_where_the_braking_into_the_corner_starts_even_in_the_split_before():
    # Vale / Club at Silverstone: braking for Club starts inside the Vale section, whose slowest point
    # (its end) is already in that braking zone
    ch = _lap()
    splits = [Split("S1", 0, 450, True), Split("C", 450, 800, False), Split("S2", 800, 1000, True)]
    assert corner_metrics(ch, splits)[1]["brake_at"] == 380


def test_braking_long_before_a_flat_out_corner_is_not_its_brake_point():
    ch = _lap()
    ch["speed"] = np.where(
        ch["dist"] > 820, ch["speed"] - (ch["dist"] - 820) * 0.05, ch["speed"]
    )  # slower towards the end
    assert corner_metrics(ch, SPLITS)[2]["brake_at"] is None


def test_trail_braking_hovering_at_the_threshold_is_still_one_braking_zone():
    ch = _lap()
    d = ch["dist"]
    ch["brake"] = np.select(
        [(d >= 380) & (d < 440), (d >= 440) & (d < 470), (d >= 470) & (d < 480)],
        [1.0, 0.099, 0.15],
        0.0,
    )
    assert corner_metrics(ch, SPLITS)[1]["brake_at"] == 380


def test_a_split_the_car_only_accelerates_through_has_no_brake_point():
    # Aintree after The Loop: its slowest point is its start, right after the previous corner's braking
    splits = [
        Split("S1", 0, 300, True),
        Split("C", 300, 500, False),
        Split("A", 500, 800, False),
        Split("S2", 800, 1000, True),
    ]
    rows = corner_metrics(_lap(), splits)
    assert rows[1]["brake_at"] == 380 and rows[2]["brake_at"] is None


# ---- lock-ups and wheelspin ----


def _with_wheels(ch, lock=None, spin=None):
    """Wheels at car speed; lock = (wheel, start, end, ratio) and spin likewise override stretches."""
    ch = dict(ch)
    for k in ("wheel_fl", "wheel_fr", "wheel_rl", "wheel_rr"):
        ch[k] = ch["speed"].copy()
    for ev in (lock, spin):
        if ev:
            wheels, a, b, ratio = ev
            on = (ch["dist"] >= a) & (ch["dist"] <= b)
            for w in wheels:
                ch[w] = np.where(on, ch["speed"] * ratio, ch[w])
    return ch


def test_lockup_in_the_braking_zone():
    ch = _with_wheels(_lap(), lock=(["wheel_fl"], 400, 420, 0.5))
    c = corner_metrics(ch, SPLITS)[1]
    assert c["lockup"] == {"wheels": "FL", "at": 400, "slip": 50, "m": 20}
    assert c["spin"] is None


def test_wheelspin_on_the_way_out():
    ch = _with_wheels(_lap(), spin=(["wheel_rl", "wheel_rr"], 600, 610, 1.2))
    c = corner_metrics(ch, SPLITS)[1]
    assert c["spin"] == {"wheels": "RL RR", "at": 600, "slip": 20, "m": 10}
    assert c["lockup"] is None


def test_a_slip_glitch_shorter_than_3_m_is_ignored():
    ch = _with_wheels(_lap(), lock=(["wheel_fr"], 410, 411, 0.3))
    assert corner_metrics(ch, SPLITS)[1]["lockup"] is None


def test_lockup_in_a_braking_zone_that_starts_in_the_split_before():
    ch = _with_wheels(_lap(), lock=(["wheel_fl"], 385, 400, 0.6))
    splits = [Split("S1", 0, 450, True), Split("C", 450, 800, False), Split("S2", 800, 1000, True)]
    assert corner_metrics(ch, splits)[1]["lockup"]["at"] == 385


def test_no_wheel_channels_no_slip_keys():
    c = corner_metrics(_lap(), SPLITS)[1]
    assert "lockup" not in c and "spin" not in c
