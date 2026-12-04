"""The canonical lap format: the contract every source plugin delivers."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from datetime import datetime

import numpy as np

# Required: time s, dist m (from the line), speed km/h, x/z metres in a flat local frame shared
# with the source's track geometry.
REQUIRED_CHANNELS: tuple[str, ...] = ("time", "dist", "speed", "x", "z")
# Optional: throttle/brake 0-1, steer -1..1, gear int (-1 R, 0 N), rpm, y metres,
# wheel_* = each wheel's linear speed in km/h (FL, FR, RL, RR); g_lat / g_lon = acceleration in g,
# g_lat + in right-hand corners, g_lon + accelerating and - braking.
WHEELS: tuple[str, ...] = ("wheel_fl", "wheel_fr", "wheel_rl", "wheel_rr")
OPTIONAL_CHANNELS: tuple[str, ...] = (
    ("throttle", "brake", "steer", "gear", "rpm", "y") + WHEELS + ("g_lat", "g_lon")
)
CHANNELS: tuple[str, ...] = REQUIRED_CHANNELS + OPTIONAL_CHANNELS
FORMAT_VERSION = 2

_DATETIME_FIELDS = ("session_started", "recorded_at")


def fmt_lap_time(ms: int) -> str:
    minutes, rest = divmod(ms, 60_000)
    return f"{minutes}:{rest / 1000:06.3f}"


def describe_lap(lap: Lap) -> str:
    m = lap.meta
    flags = (
        ["valid" if m.valid else "track limits"]
        + (["out lap"] if m.out_lap else [])
        + (["in lap"] if m.in_lap else [])
    )
    return f"saved lap {m.lap_number:<3} {fmt_lap_time(m.lap_time_ms)}  {', '.join(flags)}"


def make_session_id(source: str, started: datetime) -> str:
    return f"{source}-{started:%Y%m%d-%H%M%S}"


@dataclass
class LapMeta:
    source: str  # plugin id that produced the lap, e.g. "ac"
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
        if "source" not in d and "game" in d:  # format 1
            d = {**d, "source": d["game"]}
        kw = {k: v for k, v in d.items() if k in known}
        for key in _DATETIME_FIELDS:
            kw[key] = datetime.fromisoformat(kw[key])
        return cls(**kw)


@dataclass
class Lap:
    meta: LapMeta
    channels: dict[str, np.ndarray]

    def __post_init__(self) -> None:
        missing = [c for c in REQUIRED_CHANNELS if c not in self.channels]
        if missing:
            raise ValueError(f"lap is missing channels: {', '.join(missing)}")
        lengths = {name: len(arr) for name, arr in self.channels.items()}
        if len(set(lengths.values())) > 1:
            raise ValueError(f"channel lengths differ: {lengths}")
