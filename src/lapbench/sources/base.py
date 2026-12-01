"""The source-independent contracts every data source plugin implements."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from ..model import Lap


@dataclass(frozen=True)
class SessionKey:
    source: str
    track: str
    layout: str
    car: str
    session_type: str = ""
    driver: str = ""
    track_name: str | None = None
    car_name: str | None = None

    def same_session(self, other: SessionKey | None) -> bool:
        if other is None:
            return False
        return (self.source, self.track, self.layout, self.car, self.session_type) == (
            other.source, other.track, other.layout, other.car, other.session_type)


@dataclass(frozen=True)
class Frame:
    """One poll of a live source: the car state plus what the recorder needs to split laps."""
    live: bool                  # running and not paused / in a replay
    session: SessionKey
    completed_laps: int
    last_lap_ms: int | None     # official time of the last completed lap, if the source reports one
    in_pit_lane: bool
    off_track: bool             # the source's own notion of a track-limits cut
    norm_pos: float             # 0..1 along the lap
    track_length: float | None
    speed: float                # km/h
    x: float                    # metres, same frame as the track geometry
    z: float
    # optional: None = this source does not provide it
    y: float | None = None
    throttle: float | None = None
    brake: float | None = None
    steer: float | None = None
    gear: int | None = None
    rpm: float | None = None
    wheel_speeds: tuple[float, float, float, float] | None = None   # km/h, FL FR RL RR
    g_lat: float | None = None   # g, + in right-hand corners
    g_lon: float | None = None   # g, + accelerating, - braking


@dataclass(frozen=True)
class TrackSection:
    """A named part of the lap (a corner or a straight) as fractions 0..1 of the lap from the line.
    end < start means the section spans the line."""
    name: str
    start: float
    end: float


@dataclass
class TrackGeometry:
    length: float
    center: np.ndarray           # (n, 2) x, z
    left: np.ndarray | None      # (n, 2) or None when the source has no edges
    right: np.ndarray | None
    name: str | None = None
    sections: tuple[TrackSection, ...] = ()     # named corners; none = the app finds corners from the laps


class LiveSource(Protocol):
    name: str
    sample_hz: float        # how often the recorder should poll this source (samples per second)

    def poll(self) -> Frame | None: ...

    def close(self) -> None: ...


class FileImporter(Protocol):
    name: str
    extensions: tuple[str, ...]

    def load(self, path: Path, **meta) -> list[Lap]: ...


class TrackGeometryProvider(Protocol):
    def get(self, track: str, layout: str) -> TrackGeometry | None: ...
