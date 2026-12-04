"""Live AC source: shared memory -> Frame."""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

from ..base import Frame
from . import install
from .mapping import frame_from_pages
from .shm import SharedMemoryReader

log = logging.getLogger(__name__)

# Recording rate. AC publishes at its physics rate (~333 Hz); 60-120 Hz is plenty.
SAMPLE_HZ = 60.0


class ACLiveSource:
    name = "ac"
    sample_hz = SAMPLE_HZ

    def __init__(self, reader=None, root: Path | None = None):
        self.reader = reader or SharedMemoryReader()
        self._root = root or install.AC_ROOT
        self._root_resolved = self._root is not None
        # Display names come from files on disk, so look each track and car up only once.
        self._names = lru_cache(maxsize=32)(self._lookup_names)

    def _lookup_names(self, track: str, layout: str, car: str) -> tuple[str | None, str | None]:
        if not self._root_resolved:
            self._root = install.find_ac_root()
            self._root_resolved = True
        if self._root is None:
            return None, None

        track_name = install.track_name(self._root, track, layout)
        car_name = install.car_name(self._root, car)
        return track_name, car_name

    def poll(self) -> Frame | None:
        try:
            pages = self.reader.read()
        except (OSError, ValueError) as exc:
            log.debug("AC shared memory not readable: %s", exc)
            return None

        return frame_from_pages(*pages, names=self._names)

    def close(self) -> None:
        self.reader.close()
