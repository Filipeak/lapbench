"""Game-independent lap maths."""
from __future__ import annotations

import numpy as np


def lap_distance(norm_pos: np.ndarray, track_length: float) -> np.ndarray:
    """Normalised track position -> metres from the line, unwrapping samples that straddle it."""
    p = np.asarray(norm_pos, dtype=float).copy()
    step = np.diff(p)
    p[1:] += np.cumsum(step < -0.5) - np.cumsum(step > 0.5)   # make the position continuous across the line
    if len(p) and p[0] > 0.5 and p[-1] > 1.5:
        p -= 1.0                     # the lap counter ticked just before the position wrapped
    return np.maximum.accumulate(np.clip(p * track_length, 0.0, track_length))


def integrate_distance(speed_kmh: np.ndarray, time_s: np.ndarray) -> np.ndarray:
    v = np.asarray(speed_kmh, dtype=float) / 3.6
    t = np.asarray(time_s, dtype=float)
    steps = (v[1:] + v[:-1]) / 2 * np.diff(t)
    return np.concatenate(([0.0], np.cumsum(steps)))
