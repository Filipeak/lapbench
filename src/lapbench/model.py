"""The canonical lap format: the contract every source plugin delivers."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from datetime import datetime

import numpy as np

# Required channels and their units:
#   time     s
#   dist     m from the line
#   speed    km/h
#   x, z     m, in a flat local frame shared with the source's track geometry
REQUIRED_CHANNELS: tuple[str, ...] = ("time", "dist", "speed", "x", "z")

# Each wheel's linear speed in km/h (FL, FR, RL, RR).
WHEELS: tuple[str, ...] = ("wheel_fl", "wheel_fr", "wheel_rl", "wheel_rr")

# Optional channels and their units:
#   throttle, brake    0..1
#   steer              -1..1
#   gear               int (-1 R, 0 N)
#   rpm
#   y                  m
#   wheel_*            see WHEELS
#   g_lat, g_lon       acceleration in g: g_lat + in right-hand corners, g_lon + accelerating
#                      and - braking
OPTIONAL_CHANNELS: tuple[str, ...] = (
    "throttle",
    "brake",
    "steer",
    "gear",
    "rpm",
    "y",
    *WHEELS,
    "g_lat",
    "g_lon",
)

CHANNELS: tuple[str, ...] = REQUIRED_CHANNELS + OPTIONAL_CHANNELS
FORMAT_VERSION = 2

_DATETIME_FIELDS = ("session_started", "recorded_at")


def fmt_lap_time(ms: int) -> str:
    """A lap time in milliseconds as m:ss.sss."""
    minutes, rest = divmod(ms, 60_000)
    return f"{minutes}:{rest / 1000:06.3f}"


def describe_lap(lap: Lap) -> str:
    """One line about a saved lap: its number, time and flags."""
    meta = lap.meta

    flags = ["valid" if meta.valid else "track limits"]
    if meta.out_lap:
        flags.append("out lap")
    if meta.in_lap:
        flags.append("in lap")

    lap_time = fmt_lap_time(meta.lap_time_ms)
    return f"saved lap {meta.lap_number:<3} {lap_time}  {', '.join(flags)}"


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
        data = asdict(self)
        for key in _DATETIME_FIELDS:
            data[key] = data[key].isoformat()

        return data

    @classmethod
    def from_dict(cls, d: dict) -> LapMeta:
        # Format 1 called the source "game".
        if "source" not in d and "game" in d:
            d = {**d, "source": d["game"]}

        known = {field.name for field in fields(cls)}
        kwargs = {key: value for key, value in d.items() if key in known}
        for key in _DATETIME_FIELDS:
            kwargs[key] = datetime.fromisoformat(kwargs[key])

        return cls(**kwargs)


@dataclass
class Lap:
    meta: LapMeta
    channels: dict[str, np.ndarray]

    def __post_init__(self) -> None:
        missing = [name for name in REQUIRED_CHANNELS if name not in self.channels]
        if missing:
            raise ValueError(f"lap is missing channels: {', '.join(missing)}")

        lengths = {name: len(values) for name, values in self.channels.items()}
        if len(set(lengths.values())) > 1:
            raise ValueError(f"channel lengths differ: {lengths}")
