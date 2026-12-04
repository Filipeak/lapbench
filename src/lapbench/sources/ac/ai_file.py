"""Track geometry from AC's AI line file.

The file is content/tracks/<track>/[<layout>/]ai/fast_lane.ai. Corner names come from
data/sections.ini in the same track folder.

Format (version 7): header <4i> (version, n, lapTime, sampleCount); n x <4fi> (x, y, z, length, id);
<i> extra count; n x <18f> where [5] = sideLeft and [6] = sideRight; trailing data ignored.
"""

from __future__ import annotations

import logging
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ...analysis import track_edges
from ..base import TrackGeometry
from . import install
from .sections import read_sections

log = logging.getLogger(__name__)

_POINT = np.dtype([("x", "<f4"), ("y", "<f4"), ("z", "<f4"), ("length", "<f4"), ("id", "<i4")])
_EXTRA = np.dtype(("<f4", 18))


@dataclass
class AiLine:
    points: np.ndarray  # (n, 3) x, y, z
    length: np.ndarray  # (n,) metres along the line
    side_left: np.ndarray
    side_right: np.ndarray


def read_ai_line(path: Path) -> AiLine:
    data = Path(path).read_bytes()

    # The header is 16 bytes; the points follow it.
    _version, count, _lap_time, _sample_count = struct.unpack_from("<4i", data, 0)
    points = np.frombuffer(data, dtype=_POINT, count=count, offset=16)

    extra_offset = 16 + count * _POINT.itemsize
    (extra_count,) = struct.unpack_from("<i", data, extra_offset)
    if extra_count != count:
        raise ValueError(f"AI file {path}: {extra_count} extra records for {count} points")
    extra = np.frombuffer(data, dtype=_EXTRA, count=count, offset=extra_offset + 4)

    xyz = np.column_stack([points["x"], points["y"], points["z"]]).astype(float)
    return AiLine(
        points=xyz,
        length=points["length"].astype(float),
        side_left=extra[:, 5].astype(float),
        side_right=extra[:, 6].astype(float),
    )


def ai_edges(ai: AiLine) -> tuple[np.ndarray, np.ndarray] | None:
    """(left, right) edges as (n, 2) x, z arrays; None when the file has no usable widths."""
    if np.all(ai.side_left <= 0.01) and np.all(ai.side_right <= 0.01):
        return None

    center = ai.points[:, [0, 2]]
    return track_edges(center, ai.side_left, ai.side_right)


class ACGeometryProvider:
    def __init__(self, root: Path | None = None):
        self._root = root or install.AC_ROOT
        self._root_resolved = self._root is not None
        self._cache: dict[tuple[str, str], TrackGeometry | None] = {}

    def _ac_root(self) -> Path | None:
        """The AC install folder, looked up through Steam on first use if none was given."""
        if not self._root_resolved:
            self._root = install.find_ac_root()
            self._root_resolved = True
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

        track_folder = install.track_dir(root, track, layout)
        path = track_folder / "ai" / "fast_lane.ai"
        if not path.exists():
            return None

        try:
            ai = read_ai_line(path)
        except (OSError, ValueError, struct.error) as exc:
            log.warning("cannot read AI line %s: %s", path, exc)
            return None

        edges = ai_edges(ai)
        if edges:
            left, right = edges
        else:
            left = None
            right = None

        name = install.track_name(root, track, layout)
        sections = read_sections(track_folder / "data" / "sections.ini")

        return TrackGeometry(
            length=float(ai.length[-1]),
            center=ai.points[:, [0, 2]],
            left=left,
            right=right,
            name=name,
            sections=sections,
        )
