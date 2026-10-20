"""Live AC source: shared memory -> Frame."""
from __future__ import annotations

import logging
from functools import lru_cache

from ...config import Settings
from ..base import Frame
from . import install
from .mapping import frame_from_pages
from .shm import SharedMemoryReader

log = logging.getLogger(__name__)

DEFAULT_SAMPLE_HZ = 60.0     # AC publishes at its physics rate (~333 Hz); 60 is plenty for lap analysis


def ac_sample_hz(settings: Settings) -> float:
    """Recording rate for AC: [ac] sample_hz in lapbench.toml, default 60."""
    return float(settings.plugin("ac").get("sample_hz", DEFAULT_SAMPLE_HZ))


class ACLiveSource:
    name = "ac"

    def __init__(self, settings: Settings, reader=None):
        self.reader = reader or SharedMemoryReader()
        self.sample_hz = ac_sample_hz(settings)
        self._root = install.configured_root(settings)
        self._root_resolved = self._root is not None
        self._names = lru_cache(maxsize=32)(self._lookup_names)

    def _lookup_names(self, track: str, layout: str, car: str) -> tuple[str | None, str | None]:
        if not self._root_resolved:
            self._root, self._root_resolved = install.find_ac_root(), True
        if self._root is None:
            return None, None
        return install.track_name(self._root, track, layout), install.car_name(self._root, car)

    def poll(self) -> Frame | None:
        try:
            pages = self.reader.read()
        except (OSError, ValueError) as exc:
            log.debug("AC shared memory not readable: %s", exc)
            return None
        return frame_from_pages(*pages, names=self._names)

    def close(self) -> None:
        self.reader.close()
