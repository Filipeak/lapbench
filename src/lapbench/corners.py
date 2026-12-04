"""Corners: splitting a lap into named parts and measuring what the driver did in each.

Splits cover the whole lap with no gaps, so a lap's split times add up to its lap time, and the
best time of each split over many laps adds up to a theoretical best. Game-independent: works on
canonical channels only.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np

from .sources.base import TrackSection

# The brake pedal above BRAKE_ON means braking, and once braking, the driver is still braking
# while it stays above BRAKE_HOLD (trail braking hovers near BRAKE_ON).
BRAKE_ON = 0.1
BRAKE_HOLD = 0.02
FULL_THROTTLE = 0.95

# Braking that ends further than this before a corner's slowest point isn't for that corner.
BRAKE_LOOKBACK_M = 200.0
EDGE_SLACK_M = 25.0  # a lap must reach this close to a split's ends to be measured there

# Corner detection resamples speed every GRID_M metres and smooths it over SMOOTH_PTS samples
# (25 m).
GRID_M = 5.0
SMOOTH_PTS = 5

# A corner slows the car by at least MIN_DROP_KMH, and by at least MIN_DROP_FRAC (4 %) of the
# speed before it.
MIN_DROP_KMH = 8.0
MIN_DROP_FRAC = 0.04

# A wheel 20 % slower than the car while braking is locking up, and one 10 % faster while on the
# throttle (above SPIN_THROTTLE) is spinning.
LOCK_RATIO = 0.80
SPIN_RATIO = 1.10
SPIN_THROTTLE = 0.3
SLIP_MIN_KMH = 30.0  # slip below this speed is ignored (ratios are noisy when slow)
SLIP_MIN_M = 3.0  # and so is slip shorter than this (single-sample glitches, kerbs)

WHEELS = (("FL", "wheel_fl"), ("FR", "wheel_fr"), ("RL", "wheel_rl"), ("RR", "wheel_rr"))


@dataclass(frozen=True)
class Split:
    name: str
    start: float  # m from the line
    end: float
    straight: bool = False


def splits_from_sections(sections: Iterable[TrackSection], length: float) -> list[Split]:
    """Contiguous splits from a track's named sections.

    Each gap between two sections is shared at its middle. A section that spans the line keeps
    only its part after the line: the part before it goes to the last split, so no corner appears
    twice. Fewer than two usable sections gives no splits.
    """
    sections = list(sections)
    starts_at_line = {section.name for section in sections if section.start <= 0.001}

    # (start, end, name), as fractions of the lap clipped to 0..1.
    parts = []
    for section in sections:
        start = float(section.start)
        end = float(section.end)

        if end < start:
            # The section spans the line.
            start = 0.0
        elif end >= 0.999 and start > 0.5 and section.name in starts_at_line:
            # The half before the line of a section split in two.
            continue

        start = max(start, 0.0)
        end = min(end, 1.0)
        if end > start:
            parts.append((start, end, section.name))

    parts.sort()
    if len(parts) < 2:
        return []

    midpoints = [(a[1] + b[0]) / 2 for a, b in zip(parts, parts[1:])]
    bounds = np.maximum.accumulate([0.0, *midpoints, 1.0])

    splits = []
    for i, (_, _, name) in enumerate(parts):
        start, end = bounds[i], bounds[i + 1]
        if end <= start:
            continue

        is_straight = "straight" in name.lower()
        splits.append(Split(name, float(start * length), float(end * length), is_straight))

    return splits if len(splits) >= 2 else []


def _monotone(dist, *arrays):
    """Distance made non-decreasing, keeping the first sample of every run of equal distance.

    Returns the kept distances followed by each of `arrays` at the kept samples.
    """
    d = np.maximum.accumulate(np.asarray(dist, dtype=float))

    if len(d):
        keep = np.r_[True, np.diff(d) > 0]
    else:
        keep = np.zeros(0, bool)

    kept_arrays = tuple(np.asarray(array, dtype=float)[keep] for array in arrays)
    return (d[keep], *kept_arrays)


def _prominent_minima(v: np.ndarray) -> list[int]:
    """Indices of speed minima the car has to slow down for: deep enough on both sides."""
    minima = []
    for i in range(1, len(v) - 1):
        is_local_minimum = v[i] <= v[i - 1] and v[i] < v[i + 1]
        if not is_local_minimum:
            continue

        # Walk out each way until the speed drops below this minimum, noting the top speed.
        peaks = []
        for step in (-1, 1):
            j = i
            top = v[i]
            while 0 <= j + step < len(v) and v[j + step] >= v[i]:
                j += step
                top = max(top, v[j])
            peaks.append(top)

        lower_peak = min(peaks)
        required_drop = max(MIN_DROP_KMH, MIN_DROP_FRAC * lower_peak)
        if lower_peak - v[i] >= required_drop:
            minima.append(i)

    return minima


def detect_splits(dist, speed, length: float) -> list[Split]:
    """Splits found in one lap's speed: one per corner (T1, T2, ...).

    Each split runs from the fastest point before its corner to the fastest point after it. A lap
    with no real corner gives no splits.
    """
    d, v = _monotone(dist, speed)
    if len(d) < 2 or length <= 0:
        return []

    grid = np.arange(0.0, length, GRID_M)
    raw = np.interp(grid, d, v)

    pad = SMOOTH_PTS // 2
    padded = np.pad(raw, pad, mode="edge")
    kernel = np.ones(SMOOTH_PTS) / SMOOTH_PTS
    smoothed = np.convolve(padded, kernel, "valid")

    minima = _prominent_minima(smoothed)
    if not minima:
        return []

    # Corners are found in the smoothed speed, but split at the fastest point of the raw speed.
    bounds = [0.0]
    for this_corner, next_corner in zip(minima, minima[1:]):
        fastest = this_corner + int(np.argmax(raw[this_corner : next_corner + 1]))
        bounds.append(float(grid[fastest]))
    bounds.append(float(length))

    return [Split(f"T{i + 1}", bounds[i], bounds[i + 1]) for i in range(len(minima))]


def _num(x, digits: int):
    """`x` as a float rounded to `digits`, or None if it is not finite."""
    x = float(x)
    return round(x, digits) if math.isfinite(x) else None


def value_at(ch: dict, name: str, dist: float, digits: int = 2):
    """A channel's value at a distance along the lap (None if not finite)."""
    d, y = _monotone(ch["dist"], ch[name])
    if not len(d):
        return None

    return _num(np.interp(dist, d, y), digits)


def _brake_onset(d, brake: np.ndarray, min_at: float, prev_min_at: float):
    """Start of the braking zone that leads into the slowest point at `min_at`.

    The zone may start anywhere, since a split boundary can sit inside a braking zone. It must end
    after the previous split's slowest point (else it was for that corner) and within
    BRAKE_LOOKBACK_M before this one; otherwise None.
    """
    in_window = (d > prev_min_at) & (d <= min_at) & (d >= min_at - BRAKE_LOOKBACK_M)
    braking = np.nonzero((brake >= BRAKE_ON) & in_window)[0]
    if not len(braking):
        return None

    # Walk back from the last firm braking sample for as long as the pedal is still held ...
    last = braking[-1]
    zone_start = last
    while zone_start > 0 and brake[zone_start - 1] > BRAKE_HOLD:
        zone_start -= 1

    # ... then forward again to the first firm press in that zone.
    pressed = brake[zone_start : last + 1] >= BRAKE_ON
    first_firm = zone_start + int(np.argmax(pressed))
    return _num(d[first_firm], 1)


def _first(d, on: np.ndarray, lo: float, hi: float):
    """Distance of the first sample from `lo` to `hi` where `on` is true, or None."""
    hits = np.nonzero((d >= lo) & (d <= hi) & on)[0]
    if not len(hits):
        return None

    return _num(d[hits[0]], 1)


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """(first, last) index of every run of True."""
    edges = np.diff(np.r_[0, mask.astype(np.int8), 0])
    firsts = np.nonzero(edges == 1)[0]
    lasts = np.nonzero(edges == -1)[0] - 1
    return list(zip(firsts, lasts))


def _worst_slip(d, ratios: np.ndarray, names: list[str], mask: np.ndarray, lock: bool):
    """The worst slip event in `mask` lasting SLIP_MIN_M or more, or None.

    The event is a dict: {wheels, at (m), slip (%), m (length)}.
    """
    worst = None
    for first, last in _runs(mask):
        length = d[last] - d[first]
        if length < SLIP_MIN_M:
            continue

        event = ratios[:, first : last + 1]
        if lock:
            slip = (1 - event.min()) * 100
            wheels = [name for name, wheel in zip(names, event) if wheel.min() < LOCK_RATIO]
        else:
            slip = (event.max() - 1) * 100
            wheels = [name for name, wheel in zip(names, event) if wheel.max() > SPIN_RATIO]

        if worst is None or slip > worst["slip"]:
            worst = {
                "wheels": " ".join(wheels),
                "at": _num(d[first], 1),
                "slip": int(round(slip)),
                "m": _num(length, 1),
            }

    return worst


def _pedal(ch: dict, name: str) -> np.ndarray | None:
    """A pedal channel with missing samples as 0, or None if the lap does not have it."""
    if name not in ch:
        return None

    return np.nan_to_num(np.asarray(ch[name], dtype=float))


def _wheel_ratios(ch: dict, speed: np.ndarray, keys: list[str]) -> np.ndarray:
    """Each wheel's speed over the car's, one row per wheel.

    The ratio is 1.0 where it is unknown, including where the car is at or below 1 km/h.
    """
    car_speed = np.where(speed > 1, speed, np.nan)

    rows = []
    for key in keys:
        ratio = np.asarray(ch[key], dtype=float) / car_speed
        rows.append(np.nan_to_num(ratio, nan=1.0))

    return np.vstack(rows)


def _falls_short(d, split: Split) -> bool:
    """Whether the lap starts after or ends before `split` by more than EDGE_SLACK_M."""
    starts_too_late = d[0] > split.start + EDGE_SLACK_M
    ends_too_early = d[-1] < split.end - EDGE_SLACK_M
    return starts_too_late or ends_too_early


def corner_metrics(ch: dict, splits: list[Split]) -> list[dict | None]:
    """What the driver did in each split, or None for a split the lap does not cover.

    Each row has the time (s); the entry, min and exit speed (km/h), where entry and exit are at
    the split's ends; and, in m from the line, where the minimum is, where the braking into it
    starts and where full throttle comes back after it. With wheel speeds, a row also has the
    worst lock-up (in the braking zone into the corner and the corner itself) and the worst
    wheelspin (in the corner), or None.
    """
    d_all = np.maximum.accumulate(np.asarray(ch["dist"], dtype=float))
    speed = np.asarray(ch["speed"], dtype=float)
    d, t, v = _monotone(ch["dist"], ch["time"], ch["speed"])

    brake = _pedal(ch, "brake")
    throttle = _pedal(ch, "throttle")
    full = throttle >= FULL_THROTTLE if throttle is not None else None

    present = [(name, key) for name, key in WHEELS if key in ch]
    names = [name for name, _ in present]
    ratios = None
    locking = None
    spinning = None
    if present:
        ratios = _wheel_ratios(ch, speed, [key for _, key in present])
        fast = np.nan_to_num(speed) > SLIP_MIN_KMH
        if brake is not None:
            locking = fast & (brake >= BRAKE_ON) & (ratios.min(axis=0) < LOCK_RATIO)
        if throttle is not None:
            spinning = fast & (throttle >= SPIN_THROTTLE) & (ratios.max(axis=0) > SPIN_RATIO)

    rows = []
    prev_min_at = -np.inf
    for split in splits:
        inside = np.nonzero((d_all >= split.start) & (d_all <= split.end))[0]
        if not len(inside) or _falls_short(d, split):
            rows.append(None)
            continue

        split_speed = speed[inside]
        if np.isfinite(split_speed).any():
            slowest = inside[np.nanargmin(split_speed)]
        else:
            slowest = inside[0]
        min_at = float(d_all[slowest])

        brake_at = None
        if brake is not None:
            brake_at = _brake_onset(d_all, brake, min_at, prev_min_at)

        full_at = None
        if full is not None:
            full_at = _first(d_all, full, min_at, split.end)

        start_time = np.interp(split.start, d, t)
        end_time = np.interp(split.end, d, t)
        row = {
            "time": _num(end_time - start_time, 3),
            "entry": _num(np.interp(split.start, d, v), 1),
            "min": _num(speed[slowest], 1),
            "min_at": _num(min_at, 1),
            "exit": _num(np.interp(split.end, d, v), 1),
            "brake_at": brake_at,
            "full_at": full_at,
        }

        if present:
            lock_from = split.start
            if brake_at is not None:
                lock_from = min(split.start, brake_at)

            lockup = None
            if locking is not None:
                in_zone = (d_all >= lock_from) & (d_all <= split.end)
                lockup = _worst_slip(d_all, ratios, names, locking & in_zone, lock=True)

            spin = None
            if spinning is not None:
                in_split = (d_all >= split.start) & (d_all <= split.end)
                spin = _worst_slip(d_all, ratios, names, spinning & in_split, lock=False)

            row["lockup"] = lockup
            row["spin"] = spin

        rows.append(row)
        prev_min_at = min_at

    return rows


def best_per_split(
    rows_by_lap: dict[str, list[dict | None]], clean: set[str]
) -> tuple[list[dict | None], float | None]:
    """The fastest clean run of every split, and their total: the theoretical best.

    Each run is {"lap": id, **metrics}, or None if no clean lap has a time for that split. The
    theoretical best is None unless every split has a clean run.
    """
    split_count = max((len(rows) for rows in rows_by_lap.values()), default=0)

    best = []
    for i in range(split_count):
        runs = []
        for lap, rows in rows_by_lap.items():
            if lap not in clean or i >= len(rows):
                continue

            row = rows[i]
            if row and row["time"] is not None:
                runs.append((row["time"], lap))

        if runs:
            _, fastest_lap = min(runs)
            best.append({"lap": fastest_lap, **rows_by_lap[fastest_lap][i]})
        else:
            best.append(None)

    if best and all(best):
        theoretical = round(sum(run["time"] for run in best), 3)
    else:
        theoretical = None

    return best, theoretical
