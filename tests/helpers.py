"""Shared test builders."""
from datetime import datetime

import numpy as np

from telemetry.model import CHANNELS, LapMeta


def make_meta(**kw) -> LapMeta:
    base = dict(
        game="ac", track="t", layout="", car="c1",
        session_id="ac-20261020-143200", session_started=datetime(2026, 10, 20, 14, 32, 0),
        lap_number=2, lap_time_ms=60_000, valid=True, out_lap=False, in_lap=False,
        track_length=1000.0, sample_hz=60.0, recorded_at=datetime(2026, 10, 20, 14, 34, 0),
    )
    base.update(kw)
    return LapMeta(**base)


def make_channels(n: int) -> dict[str, np.ndarray]:
    ch = {name: np.linspace(0, 1, n) for name in CHANNELS}
    ch["gear"] = np.full(n, 3, dtype=np.int64)
    return ch
