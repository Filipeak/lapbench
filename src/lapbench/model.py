"""The canonical lap format every source converts into."""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from datetime import datetime

import numpy as np

# time s, dist m, speed km/h, throttle 0-1, brake 0-1, steer -1..1, gear int (-1 R, 0 N),
# rpm, x/y/z world metres (same frame as the track geometry)
CHANNELS: tuple[str, ...] = ("time", "dist", "speed", "throttle", "brake", "steer", "gear", "rpm", "x", "y", "z")
FORMAT_VERSION = 1

_DATETIME_FIELDS = ("session_started", "recorded_at")


def make_session_id(game: str, started: datetime) -> str:
    return f"{game}-{started:%Y%m%d-%H%M%S}"


@dataclass
class LapMeta:
    game: str
    track: str
    layout: str
    car: str
    session_id: str
    session_started: datetime
    lap_number: int
    lap_time_ms: int
    valid: bool
    out_lap: bool
    in_lap: bool
    track_length: float | None
    sample_hz: float
    recorded_at: datetime
    driver: str = ""
    session_type: str = ""
    track_name: str | None = None
    car_name: str | None = None

    @property
    def id(self) -> str:
        return f"{self.session_id}-{self.lap_number:03d}"

    def to_dict(self) -> dict:
        d = asdict(self)
        for key in _DATETIME_FIELDS:
            d[key] = d[key].isoformat()
        return d

    @classmethod
    def from_dict(cls, d: dict) -> LapMeta:
        known = {f.name for f in fields(cls)}
        kw = {k: v for k, v in d.items() if k in known}
        for key in _DATETIME_FIELDS:
            kw[key] = datetime.fromisoformat(kw[key])
        return cls(**kw)


@dataclass
class Lap:
    meta: LapMeta
    channels: dict[str, np.ndarray]

    def __post_init__(self) -> None:
        missing = [c for c in CHANNELS if c not in self.channels]
        if missing:
            raise ValueError(f"lap is missing channels: {', '.join(missing)}")
        lengths = {name: len(arr) for name, arr in self.channels.items()}
        if len(set(lengths.values())) > 1:
            raise ValueError(f"channel lengths differ: {lengths}")
