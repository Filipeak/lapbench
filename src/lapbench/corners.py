"""Corners: splitting a lap into named parts, what the driver did in each, and the best of each over many laps.

Splits cover the whole lap with no gaps, so a lap's split times add up to its lap time and the best
split times add up to a theoretical best. Game-independent: works on canonical channels only.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np

from .sources.base import TrackSection

BRAKE_ON = 0.1  # brake pedal above this = braking ...
BRAKE_HOLD = (
    0.02  # ... and once braking, still braking above this (trail braking hovers near BRAKE_ON)
)
FULL_THROTTLE = 0.95
BRAKE_LOOKBACK_M = (
    200.0  # braking that ends further than this before a corner's slowest point isn't for it
)
EDGE_SLACK_M = 25.0  # a lap must reach this close to a split's ends to be measured there
GRID_M = 5.0  # corner detection resamples speed every 5 m ...
SMOOTH_PTS = 5  # ... and smooths it over 25 m
MIN_DROP_KMH = 8.0  # a corner slows the car by at least this much ...
MIN_DROP_FRAC = 0.04  # ... and by at least 4 % of the speed before it
LOCK_RATIO = 0.80  # a wheel 20 % slower than the car while braking is locking up ...
SPIN_RATIO = 1.10  # ... and 10 % faster while on the throttle is spinning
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
    """Contiguous splits from a track's named sections; each gap between two sections is shared at its middle.

    A section that spans the line keeps only its part after the line: the part before it goes to the
    last split, so no corner appears twice. Fewer than two usable sections gives no splits.
    """
    sections = list(sections)
    starts_at_line = {s.name for s in sections if s.start <= 0.001}
    parts = []
    for s in sections:
        start, end = float(s.start), float(s.end)
        if end < start:
            start = 0.0  # spans the line
        elif end >= 0.999 and start > 0.5 and s.name in starts_at_line:
            continue  # the half before the line of a section split in two
        start, end = max(start, 0.0), min(end, 1.0)
        if end > start:
            parts.append((start, end, s.name))
    parts.sort()
    if len(parts) < 2:
        return []
    bounds = np.maximum.accumulate(
        [0.0] + [(a[1] + b[0]) / 2 for a, b in zip(parts, parts[1:])] + [1.0]
    )
    out = [
        Split(
            name,
            float(bounds[i] * length),
            float(bounds[i + 1] * length),
            "straight" in name.lower(),
        )
        for i, (_, _, name) in enumerate(parts)
        if bounds[i + 1] > bounds[i]
    ]
    return out if len(out) >= 2 else []


def _monotone(dist, *arrays):
    """Distance made non-decreasing, keeping the first sample of every run of equal distance."""
    d = np.maximum.accumulate(np.asarray(dist, dtype=float))
    keep = np.r_[True, np.diff(d) > 0] if len(d) else np.zeros(0, bool)
    return (d[keep],) + tuple(np.asarray(a, dtype=float)[keep] for a in arrays)


def _prominent_minima(v: np.ndarray) -> list[int]:
    """Indices of speed minima the car has to slow down for: deep enough on both sides."""
    out = []
    for i in range(1, len(v) - 1):
        if not (v[i] <= v[i - 1] and v[i] < v[i + 1]):
            continue
        peaks = []
        for step in (-1, 1):  # walk out until the speed drops below this minimum
            j, top = i, v[i]
            while 0 <= j + step < len(v) and v[j + step] >= v[i]:
                j += step
                top = max(top, v[j])
            peaks.append(top)
        before = min(peaks)
        if before - v[i] >= max(MIN_DROP_KMH, MIN_DROP_FRAC * before):
            out.append(i)
    return out


def detect_splits(dist, speed, length: float) -> list[Split]:
    """Splits found in one lap's speed: one per corner (T1, T2, ...), each running from the fastest point
    before it to the fastest point after it. A lap with no real corner gives no splits."""
    d, v = _monotone(dist, speed)
    if len(d) < 2 or length <= 0:
        return []
    grid = np.arange(0.0, length, GRID_M)
    raw = np.interp(grid, d, v)
    pad = SMOOTH_PTS // 2
    minima = _prominent_minima(
        np.convolve(np.pad(raw, pad, mode="edge"), np.ones(SMOOTH_PTS) / SMOOTH_PTS, "valid")
    )
    if not minima:
        return []
    bounds = (
        [0.0]
        + [float(grid[a + int(np.argmax(raw[a : b + 1]))]) for a, b in zip(minima, minima[1:])]
        + [float(length)]
    )
    return [Split(f"T{i + 1}", bounds[i], bounds[i + 1]) for i in range(len(minima))]


def _num(x, digits: int):
    x = float(x)
    return round(x, digits) if math.isfinite(x) else None


def value_at(ch: dict, name: str, dist: float, digits: int = 2):
    """A channel's value at a distance along the lap (None if not finite)."""
    d, y = _monotone(ch["dist"], ch[name])
    return _num(np.interp(dist, d, y), digits) if len(d) else None


def _brake_onset(d, brake: np.ndarray, min_at: float, prev_min_at: float):
    """Start of the braking zone that leads into the slowest point at min_at, wherever it starts (a split
    boundary can sit inside a braking zone). The zone must end after the previous split's slowest point
    (else it was for that corner) and within BRAKE_LOOKBACK_M before this one; otherwise None."""
    idx = np.nonzero(
        (brake >= BRAKE_ON) & (d > prev_min_at) & (d <= min_at) & (d >= min_at - BRAKE_LOOKBACK_M)
    )[0]
    if not len(idx):
        return None
    last = j = idx[-1]
    while j > 0 and brake[j - 1] > BRAKE_HOLD:
        j -= 1
    first_firm = j + int(np.argmax(brake[j : last + 1] >= BRAKE_ON))
    return _num(d[first_firm], 1)


def _first(d, on: np.ndarray, lo: float, hi: float):
    idx = np.nonzero((d >= lo) & (d <= hi) & on)[0]
    return _num(d[idx[0]], 1) if len(idx) else None


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """(first, last) index of every run of True."""
    edges = np.diff(np.r_[0, mask.astype(np.int8), 0])
    return list(zip(np.nonzero(edges == 1)[0], np.nonzero(edges == -1)[0] - 1))


def _worst_slip(d, ratios: np.ndarray, names: list[str], mask: np.ndarray, lock: bool):
    """The worst slip event in `mask` lasting SLIP_MIN_M or more: {wheels, at (m), slip (%), m (length)}."""
    worst = None
    for a, b in _runs(mask):
        length = d[b] - d[a]
        if length < SLIP_MIN_M:
            continue
        seg = ratios[:, a : b + 1]
        if lock:
            slip = (1 - seg.min()) * 100
            wheels = [n for n, r in zip(names, seg) if r.min() < LOCK_RATIO]
        else:
            slip = (seg.max() - 1) * 100
            wheels = [n for n, r in zip(names, seg) if r.max() > SPIN_RATIO]
        if worst is None or slip > worst["slip"]:
            worst = {
                "wheels": " ".join(wheels),
                "at": _num(d[a], 1),
                "slip": int(round(slip)),
                "m": _num(length, 1),
            }
    return worst


def corner_metrics(ch: dict, splits: list[Split]) -> list[dict | None]:
    """Per split: time (s), entry / min / exit speed (km/h) where entry and exit are at the split's ends,
    where the minimum is, where the braking into it starts and where full throttle comes back after it
    (m from the line). With wheel speeds, also the worst lock-up (in the braking zone into the corner and
    the corner itself) and the worst wheelspin (in the corner), or None. None for a split the lap does not cover."""
    d_all = np.maximum.accumulate(np.asarray(ch["dist"], dtype=float))
    speed = np.asarray(ch["speed"], dtype=float)
    d, t, v = _monotone(ch["dist"], ch["time"], ch["speed"])
    brake = np.nan_to_num(np.asarray(ch["brake"], dtype=float)) if "brake" in ch else None
    throttle = np.nan_to_num(np.asarray(ch["throttle"], dtype=float)) if "throttle" in ch else None
    full = throttle >= FULL_THROTTLE if throttle is not None else None
    present = [(n, k) for n, k in WHEELS if k in ch]
    names, ratios, locking, spinning = [n for n, _ in present], None, None, None
    if present:
        ratios = np.vstack(
            [
                np.nan_to_num(
                    np.asarray(ch[k], dtype=float) / np.where(speed > 1, speed, np.nan), nan=1.0
                )
                for _, k in present
            ]
        )
        fast = np.nan_to_num(speed) > SLIP_MIN_KMH
        if brake is not None:
            locking = fast & (brake >= BRAKE_ON) & (ratios.min(axis=0) < LOCK_RATIO)
        if throttle is not None:
            spinning = fast & (throttle >= SPIN_THROTTLE) & (ratios.max(axis=0) > SPIN_RATIO)
    rows, prev_min_at = [], -np.inf
    for s in splits:
        inside = np.nonzero((d_all >= s.start) & (d_all <= s.end))[0]
        if not len(inside) or d[0] > s.start + EDGE_SLACK_M or d[-1] < s.end - EDGE_SLACK_M:
            rows.append(None)
            continue
        imin = (
            inside[np.nanargmin(speed[inside])] if np.isfinite(speed[inside]).any() else inside[0]
        )
        min_at = float(d_all[imin])
        brake_at = _brake_onset(d_all, brake, min_at, prev_min_at) if brake is not None else None
        row = {
            "time": _num(np.interp(s.end, d, t) - np.interp(s.start, d, t), 3),
            "entry": _num(np.interp(s.start, d, v), 1),
            "min": _num(speed[imin], 1),
            "min_at": _num(min_at, 1),
            "exit": _num(np.interp(s.end, d, v), 1),
            "brake_at": brake_at,
            "full_at": _first(d_all, full, min_at, s.end) if full is not None else None,
        }
        if present:
            lock_from = min(s.start, brake_at) if brake_at is not None else s.start
            row["lockup"] = (
                _worst_slip(
                    d_all,
                    ratios,
                    names,
                    locking & (d_all >= lock_from) & (d_all <= s.end),
                    lock=True,
                )
                if locking is not None
                else None
            )
            row["spin"] = (
                _worst_slip(
                    d_all,
                    ratios,
                    names,
                    spinning & (d_all >= s.start) & (d_all <= s.end),
                    lock=False,
                )
                if spinning is not None
                else None
            )
        rows.append(row)
        prev_min_at = min_at
    return rows


def best_per_split(
    rows_by_lap: dict[str, list[dict | None]], clean: set[str]
) -> tuple[list[dict | None], float | None]:
    """The fastest clean run of every split ({"lap": id, **metrics}) and their total, the theoretical best
    (None unless every split has a clean run)."""
    n = max((len(r) for r in rows_by_lap.values()), default=0)
    best = []
    for i in range(n):
        runs = [
            (rows[i]["time"], lap)
            for lap, rows in rows_by_lap.items()
            if lap in clean and i < len(rows) and rows[i] and rows[i]["time"] is not None
        ]
        if runs:
            _, lap = min(runs)
            best.append({"lap": lap, **rows_by_lap[lap][i]})
        else:
            best.append(None)
    theoretical = round(sum(b["time"] for b in best), 3) if best and all(best) else None
    return best, theoretical
