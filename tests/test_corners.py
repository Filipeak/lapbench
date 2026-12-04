import numpy as np
import pytest

from lapbench.corners import (
    Split,
    best_per_split,
    corner_metrics,
    detect_splits,
    splits_from_sections,
)
from lapbench.sources.base import TrackSection


def spans(splits):
    """Each split as (name, start, end), rounded to whole metres."""
    return [(split.name, round(split.start), round(split.end)) for split in splits]


def contiguous(splits, length):
    """True if the splits cover 0 to `length` with no gaps, overlaps or empty splits."""
    starts_at_zero = splits[0].start == 0
    ends_at_length = splits[-1].end == pytest.approx(length)
    each_starts_where_the_last_ended = all(
        before.end == after.start for before, after in zip(splits, splits[1:])
    )
    none_empty = all(split.end > split.start for split in splits)
    return starts_at_zero and ends_at_length and each_starts_where_the_last_ended and none_empty


# ---- splits from a track's named sections ----


def test_sections_split_at_the_middle_of_each_gap():
    sections = [
        TrackSection("B", 0.4, 0.5),
        TrackSection("A", 0.1, 0.2),
        TrackSection("Back Straight", 0.6, 0.8),
    ]

    splits = splits_from_sections(sections, 1000)

    # A ends at 200 m and B starts at 400 m, so they meet at 300 m
    assert spans(splits) == [("A", 0, 300), ("B", 300, 550), ("Back Straight", 550, 1000)]
    # a section with "straight" in its name is a straight
    assert [split.straight for split in splits] == [False, False, True]


def test_section_halves_either_side_of_the_line_keep_only_the_part_after_it():
    sections = [
        TrackSection("Pit Straight", 0.95, 1.0),
        TrackSection("Pit Straight", 0, 0.05),
        TrackSection("T1", 0.1, 0.2),
        TrackSection("T2", 0.5, 0.6),
    ]

    splits = splits_from_sections(sections, 1000)

    assert spans(splits) == [
        ("Pit Straight", 0, 75),
        ("T1", 75, 350),
        ("T2", 350, 1000),
    ]


def test_section_spanning_the_line_keeps_only_the_part_after_it():
    sections = [
        TrackSection("Pit Straight", 0.95, 0.05),
        TrackSection("T1", 0.1, 0.2),
        TrackSection("T2", 0.5, 0.6),
    ]

    splits = splits_from_sections(sections, 1000)

    assert spans(splits)[0] == ("Pit Straight", 0, 75)


def test_overlapping_sections_still_give_contiguous_splits():
    sections = [
        TrackSection("A", 0.1, 0.9),
        TrackSection("B", 0.2, 0.25),
        TrackSection("C", 0.3, 0.35),
        TrackSection("D", 0.92, 0.95),
    ]

    splits = splits_from_sections(sections, 1000)

    assert contiguous(splits, 1000)
    assert splits[0].name == "A"
    assert splits[-1].name == "D"


def test_too_few_sections_means_no_splits():
    only_one = [TrackSection("Only", 0.1, 0.2)]
    # an empty section and one beyond the end of the lap
    unusable = [TrackSection("Bad", 0.5, 0.5), TrackSection("Worse", 2, 3)]

    assert splits_from_sections(only_one, 1000) == []
    assert splits_from_sections([], 1000) == []
    assert splits_from_sections(unusable, 1000) == []


# ---- splits found in a lap's speed trace ----


def _dips(dist, dips, top=250.0):
    """A speed trace at `top`, dipping smoothly to `low` at each (at, low) in `dips`."""
    speed = np.full_like(dist, top)
    for at, low in dips:
        depth = top - low
        shape = np.exp(-(((dist - at) / 60) ** 2))
        speed -= depth * shape
    return speed


def test_detect_finds_each_slow_corner_and_splits_at_the_fastest_point_between():
    dist = np.arange(0, 2000, 1.0)
    corners = _dips(dist, [(400, 100), (1100, 150), (1700, 200)])
    # small wiggles are not corners
    wiggles = 1.5 * np.sin(dist / 9)
    speed = corners + wiggles

    splits = detect_splits(dist, speed, 2000)

    assert [split.name for split in splits] == ["T1", "T2", "T3"]
    assert contiguous(splits, 2000)
    # each split ends on the straight between two corners
    assert 550 < splits[0].end < 950
    assert 1250 < splits[1].end < 1550
    assert not any(split.straight for split in splits)


def test_detect_splits_where_the_car_is_fastest():
    dist = np.arange(0, 2000, 1.0)
    # slow at 400 m and 1000 m, fastest at 900 m in between
    knot_dist = [0, 300, 400, 700, 900, 1000, 2000]
    knot_speed = [200, 250, 100, 260, 280, 120, 220]
    speed = np.interp(dist, knot_dist, knot_speed)

    splits = detect_splits(dist, speed, 2000)

    # the last split ends at the line, so only the ends of the others are checked
    inner_ends = [round(split.end) for split in splits[:-1]]
    assert inner_ends == [900]


def test_detect_on_a_flat_out_lap_finds_nothing():
    dist = np.arange(0, 2000, 1.0)
    speed = np.full_like(dist, 200.0)

    assert detect_splits(dist, speed, 2000) == []


# ---- what happened in each split ----


def _lap(end=1000):
    """A lap with one corner, slowest (100 km/h) at 500 m.

    Brake from 380 m to 480 m; off the throttle from 380 m, half throttle from 500 m, flat out
    from 560 m.
    """
    dist = np.arange(0, end + 1, 1.0)
    speed = np.interp(dist, [0, 400, 500, 700, 1000], [200, 200, 100, 200, 200])

    # each metre takes its length over the mean speed of its two ends, in m/s
    mean_speed_mps = (speed[1:] + speed[:-1]) / 2 / 3.6
    metre_times = np.diff(dist) / mean_speed_mps
    time = np.concatenate([[0], np.cumsum(metre_times)])

    braking = (dist >= 380) & (dist < 480)
    brake = braking.astype(float)

    off_throttle = (dist >= 380) & (dist < 500)
    half_throttle = (dist >= 500) & (dist < 560)
    throttle = np.select([off_throttle, half_throttle], [0.0, 0.5], 1.0)

    return {"dist": dist, "time": time, "speed": speed, "brake": brake, "throttle": throttle}


SPLITS = [
    Split("S1", 0, 300, True),
    Split("C", 300, 800, False),
    Split("S2", 800, 1000, True),
]


def test_metrics_for_a_corner():
    channels = _lap()

    straight_1, corner, straight_2 = corner_metrics(channels, SPLITS)

    def time_at(dist):
        return np.interp(dist, channels["dist"], channels["time"])

    assert corner["time"] == pytest.approx(time_at(800) - time_at(300), abs=1e-3)
    assert corner["entry"] == 200
    assert corner["min"] == 100
    assert corner["min_at"] == 500
    assert corner["exit"] == 200
    assert corner["brake_at"] == 380
    assert corner["full_at"] == 560
    assert straight_1["brake_at"] is None

    # the split times add up to the lap time
    split_total = straight_1["time"] + corner["time"] + straight_2["time"]
    assert split_total == pytest.approx(channels["time"][-1], abs=2e-3)


def test_metrics_without_pedal_channels():
    channels = _lap()
    del channels["brake"]
    del channels["throttle"]

    corner = corner_metrics(channels, SPLITS)[1]

    assert corner["brake_at"] is None
    assert corner["full_at"] is None
    assert corner["min"] == 100


def test_split_the_lap_never_reached_has_no_metrics():
    # the lap stops at 600 m, before the last split starts
    short_lap = _lap(end=600)

    assert corner_metrics(short_lap, SPLITS)[2] is None


# ---- best of each split over many laps ----


def _row(t):
    """A corner_metrics row with split time `t` and placeholder values for the rest."""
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
    rows = {
        "a": [_row(10), _row(20)],
        "b": [_row(11), _row(18)],
        "cut": [_row(5), _row(5)],
    }

    best, theoretical = best_per_split(rows, clean={"a", "b"})

    # a has the best first split and b the best second one: 10 + 18
    assert [split_best["lap"] for split_best in best] == ["a", "b"]
    assert theoretical == pytest.approx(28)


def test_best_per_split_without_clean_laps():
    best, theoretical = best_per_split({"cut": [_row(5), None]}, clean=set())

    assert best == [None, None]
    assert theoretical is None


def test_brake_point_is_where_the_braking_into_the_corner_starts_even_in_the_split_before():
    # Vale / Club at Silverstone: braking for Club starts inside the Vale section, whose slowest
    # point (its end) is already in that braking zone
    channels = _lap()
    splits = [
        Split("S1", 0, 450, True),
        Split("C", 450, 800, False),
        Split("S2", 800, 1000, True),
    ]

    corner = corner_metrics(channels, splits)[1]

    assert corner["brake_at"] == 380


def test_braking_long_before_a_flat_out_corner_is_not_its_brake_point():
    channels = _lap()
    dist = channels["dist"]
    # slower towards the end
    slowing = channels["speed"] - (dist - 820) * 0.05
    channels["speed"] = np.where(dist > 820, slowing, channels["speed"])

    last_split = corner_metrics(channels, SPLITS)[2]

    assert last_split["brake_at"] is None


def test_trail_braking_hovering_at_the_threshold_is_still_one_braking_zone():
    channels = _lap()
    dist = channels["dist"]
    # full braking, then trailing off just under and just over the 0.1 braking threshold
    hard = (dist >= 380) & (dist < 440)
    just_under = (dist >= 440) & (dist < 470)
    just_over = (dist >= 470) & (dist < 480)
    channels["brake"] = np.select([hard, just_under, just_over], [1.0, 0.099, 0.15], 0.0)

    corner = corner_metrics(channels, SPLITS)[1]

    assert corner["brake_at"] == 380


def test_a_split_the_car_only_accelerates_through_has_no_brake_point():
    # Aintree after The Loop: its slowest point is its start, right after the previous corner's
    # braking
    splits = [
        Split("S1", 0, 300, True),
        Split("C", 300, 500, False),
        Split("A", 500, 800, False),
        Split("S2", 800, 1000, True),
    ]

    rows = corner_metrics(_lap(), splits)

    assert rows[1]["brake_at"] == 380
    assert rows[2]["brake_at"] is None


# ---- lock-ups and wheelspin ----


def _with_wheels(channels, lock=None, spin=None):
    """Add wheel speed channels that turn at the car's speed.

    `lock` and `spin` are (wheels, start, end, ratio): from `start` to `end` metres, those wheels
    turn at `ratio` times the car's speed instead.
    """
    channels = dict(channels)
    for wheel in ("wheel_fl", "wheel_fr", "wheel_rl", "wheel_rr"):
        channels[wheel] = channels["speed"].copy()

    for slip in (lock, spin):
        if not slip:
            continue
        wheels, start, end, ratio = slip
        on_stretch = (channels["dist"] >= start) & (channels["dist"] <= end)
        slipping = channels["speed"] * ratio
        for wheel in wheels:
            channels[wheel] = np.where(on_stretch, slipping, channels[wheel])

    return channels


def test_lockup_in_the_braking_zone():
    channels = _with_wheels(_lap(), lock=(["wheel_fl"], 400, 420, 0.5))

    corner = corner_metrics(channels, SPLITS)[1]

    # the front left turns at half the car's speed, so 50 % slip, from 400 m to 420 m
    assert corner["lockup"] == {"wheels": "FL", "at": 400, "slip": 50, "m": 20}
    assert corner["spin"] is None


def test_wheelspin_on_the_way_out():
    channels = _with_wheels(_lap(), spin=(["wheel_rl", "wheel_rr"], 600, 610, 1.2))

    corner = corner_metrics(channels, SPLITS)[1]

    # both rear wheels turn 20 % faster than the car, from 600 m to 610 m
    assert corner["spin"] == {"wheels": "RL RR", "at": 600, "slip": 20, "m": 10}
    assert corner["lockup"] is None


def test_a_slip_glitch_shorter_than_3_m_is_ignored():
    channels = _with_wheels(_lap(), lock=(["wheel_fr"], 410, 411, 0.3))

    corner = corner_metrics(channels, SPLITS)[1]

    assert corner["lockup"] is None


def test_lockup_in_a_braking_zone_that_starts_in_the_split_before():
    channels = _with_wheels(_lap(), lock=(["wheel_fl"], 385, 400, 0.6))
    splits = [
        Split("S1", 0, 450, True),
        Split("C", 450, 800, False),
        Split("S2", 800, 1000, True),
    ]

    corner = corner_metrics(channels, splits)[1]

    assert corner["lockup"]["at"] == 385


def test_no_wheel_channels_no_slip_keys():
    corner = corner_metrics(_lap(), SPLITS)[1]

    assert "lockup" not in corner
    assert "spin" not in corner
