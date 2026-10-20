"""Track geometry from AC's AI line file: content/tracks/<track>/[<layout>/]ai/fast_lane.ai.

Format (version 7): header <4i> (version, n, lapTime, sampleCount); n x <4fi> (x, y, z, length, id);
<i> extra count; n x <18f> where [5] = sideLeft and [6] = sideRight; trailing data ignored.
"""
from __future__ import annotations

import logging
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ...config import Settings
from ..base import TrackGeometry
from . import install

log = logging.getLogger(__name__)

_POINT = np.dtype([("x", "<f4"), ("y", "<f4"), ("z", "<f4"), ("length", "<f4"), ("id", "<i4")])
_EXTRA = np.dtype(("<f4", 18))


@dataclass
class AiLine:
    points: np.ndarray      # (n, 3) x, y, z
    length: np.ndarray      # (n,) metres along the line
    side_left: np.ndarray
    side_right: np.ndarray


def read_ai_line(path: Path) -> AiLine:
    data = Path(path).read_bytes()
    _, n, _, _ = struct.unpack_from("<4i", data, 0)
    pts = np.frombuffer(data, dtype=_POINT, count=n, offset=16)
    extra_off = 16 + n * _POINT.itemsize
    (n_extra,) = struct.unpack_from("<i", data, extra_off)
    if n_extra != n:
        raise ValueError(f"AI file {path}: {n_extra} extra records for {n} points")
    extra = np.frombuffer(data, dtype=_EXTRA, count=n, offset=extra_off + 4)
    return AiLine(
        points=np.column_stack([pts["x"], pts["y"], pts["z"]]).astype(float),
        length=pts["length"].astype(float),
        side_left=extra[:, 5].astype(float),
        side_right=extra[:, 6].astype(float),
    )


def ai_edges(ai: AiLine) -> tuple[np.ndarray, np.ndarray] | None:
    """(left, right) edges as (n, 2) x, z arrays; None when the file has no usable widths."""
    if np.all(ai.side_left <= 0.01) and np.all(ai.side_right <= 0.01):
        return None
    xz = ai.points[:, [0, 2]]
    tangent = np.roll(xz, -1, axis=0) - np.roll(xz, 1, axis=0)     # closed loop
    tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-9)
    normal = np.column_stack([-tangent[:, 1], tangent[:, 0]])
    right = xz + normal * ai.side_right[:, None]
    left = xz - normal * ai.side_left[:, None]
    return left, right


class ACGeometryProvider:
    def __init__(self, settings: Settings):
        self._root = settings.ac_root
        self._root_resolved = settings.ac_root is not None
        self._cache: dict[tuple[str, str], TrackGeometry | None] = {}

    def _ac_root(self) -> Path | None:
        if not self._root_resolved:
            self._root, self._root_resolved = install.find_ac_root(), True
        return self._root

    def get(self, track: str, layout: str) -> TrackGeometry | None:
        key = (track, layout)
        if key not in self._cache:
            self._cache[key] = self._load(track, layout)
        return self._cache[key]

    def _load(self, track: str, layout: str) -> TrackGeometry | None:
        root = self._ac_root()
        if root is None:
            return None
        path = install.track_dir(root, track, layout) / "ai" / "fast_lane.ai"
        if not path.exists():
            return None
        try:
            ai = read_ai_line(path)
        except (OSError, ValueError, struct.error) as exc:
            log.warning("cannot read AI line %s: %s", path, exc)
            return None
        edges = ai_edges(ai)
        return TrackGeometry(
            length=float(ai.length[-1]), center=ai.points[:, [0, 2]],
            left=edges[0] if edges else None, right=edges[1] if edges else None,
            name=install.track_name(root, track, layout),
        )
