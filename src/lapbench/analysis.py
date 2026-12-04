"""Game-independent lap maths."""

from __future__ import annotations

import numpy as np


def lap_distance(norm_pos: np.ndarray, track_length: float) -> np.ndarray:
    """Normalised track position -> metres from the line, unwrapping samples that straddle it."""
    p = np.asarray(norm_pos, dtype=float).copy()

    # Make the position continuous across the line.
    step = np.diff(p)
    wraps_forward = np.cumsum(step < -0.5)
    wraps_backward = np.cumsum(step > 0.5)
    p[1:] += wraps_forward - wraps_backward

    if len(p) and p[0] > 0.5 and p[-1] > 1.5:
        # The lap counter ticked just before the position wrapped.
        p -= 1.0

    metres = np.clip(p * track_length, 0.0, track_length)
    return np.maximum.accumulate(metres)


def integrate_distance(speed_kmh: np.ndarray, time_s: np.ndarray) -> np.ndarray:
    """Metres covered since the first sample, from speed over time (trapezoidal rule)."""
    v = np.asarray(speed_kmh, dtype=float) / 3.6
    t = np.asarray(time_s, dtype=float)

    steps = (v[1:] + v[:-1]) / 2 * np.diff(t)
    return np.concatenate(([0.0], np.cumsum(steps)))


def compute_delta(dist, time, ref_dist, ref_time) -> np.ndarray:
    """Time gained (-) or lost (+) against the reference lap at the same distance."""
    t = np.asarray(time, dtype=float)
    ref_d = np.maximum.accumulate(np.asarray(ref_dist, dtype=float))
    ref_t = np.asarray(ref_time, dtype=float)
    if not len(ref_d):
        return np.zeros_like(t)

    # Keep the first sample of every run of equal distance.
    keep = np.r_[True, np.diff(ref_d) > 0]
    ref_t_at_dist = np.interp(np.asarray(dist, dtype=float), ref_d[keep], ref_t[keep])
    return t - ref_t_at_dist


def tag_laps(metas) -> dict[str, list[str]]:
    """Each lap's tags, by lap id.

    The tags are 'best' (personal best), 'session best' (newest session, if not the PB),
    'track limits', 'out lap' and 'in lap'.
    """
    tags: dict[str, list[str]] = {m.id: [] for m in metas}

    eligible = [m for m in metas if m.valid and not m.out_lap and not m.in_lap]
    best = min(eligible, key=lambda m: m.lap_time_ms, default=None)
    if best:
        tags[best.id].append("best")

        newest = max(m.session_started for m in metas)
        in_newest = [m for m in eligible if m.session_started == newest]
        session_best = min(in_newest, key=lambda m: m.lap_time_ms, default=None)
        if session_best and session_best.id != best.id:
            tags[session_best.id].append("session best")

    for meta in metas:
        if not meta.valid:
            tags[meta.id].append("track limits")
        if meta.out_lap:
            tags[meta.id].append("out lap")
        if meta.in_lap:
            tags[meta.id].append("in lap")

    return tags


def loop_normals(center: np.ndarray) -> np.ndarray:
    """Unit normals (n, 2) of a closed x-z loop.

    `center + normal * w` lies on the right of travel.
    """
    # Central differences, wrapping around the loop.
    tangent = np.roll(center, -1, axis=0) - np.roll(center, 1, axis=0)
    lengths = np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-9)
    tangent = tangent / lengths

    return np.column_stack([-tangent[:, 1], tangent[:, 0]])


def track_edges(center: np.ndarray, side_left, side_right) -> tuple[np.ndarray, np.ndarray]:
    """(left, right) edges of a closed loop with per-point widths to each side."""
    normal = loop_normals(center)
    left_width = np.asarray(side_left, dtype=float)[:, None]
    right_width = np.asarray(side_right, dtype=float)[:, None]

    left = center - normal * left_width
    right = center + normal * right_width
    return left, right
