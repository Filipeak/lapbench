"""The game-independent contracts every data source implements."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from ..model import Lap


@dataclass(frozen=True)
class SessionKey:
    game: str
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
        return (self.game, self.track, self.layout, self.car, self.session_type) == (
            other.game, other.track, other.layout, other.car, other.session_type)


@dataclass(frozen=True)
class Frame:
    """One poll of a live sim: the car state plus what the recorder needs to split laps."""
    live: bool                  # running and not paused / in a replay
    session: SessionKey
    completed_laps: int
    last_lap_ms: int | None     # official time of the last completed lap, if the sim reports one
    in_pit_lane: bool
    off_track: bool             # the sim's own notion of a track-limits cut
    norm_pos: float             # 0..1 along the lap
    track_length: float | None
    speed: float
    throttle: float
    brake: float
    steer: float
    gear: int
    rpm: float
    x: float
    y: float
    z: float


@dataclass
class TrackGeometry:
    length: float
    center: np.ndarray           # (n, 2) x, z
    left: np.ndarray | None      # (n, 2) or None when the source has no edges
    right: np.ndarray | None
    name: str | None = None


class LiveSource(Protocol):
    name: str

    def poll(self) -> Frame | None: ...

    def close(self) -> None: ...


class FileImporter(Protocol):
    name: str
    extensions: tuple[str, ...]

    def load(self, path: Path, **meta) -> list[Lap]: ...


class TrackGeometryProvider(Protocol):
    def get(self, track: str, layout: str) -> TrackGeometry | None: ...
