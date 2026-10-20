"""Raw AC shared-memory capture ("probe") and replay, for checking the mapping against the real game.

File format: a gzip stream of records, each `<dIII` (t, len physics, len graphics, len static)
followed by the three page blobs. t is seconds since the capture started.
"""
from __future__ import annotations

import gzip
import struct
import threading
import time
from pathlib import Path
from typing import Iterator

from .recorder import LapRecorder
from .sources.ac.mapping import frame_from_pages

_HEADER = struct.Struct("<dIII")


class CaptureWriter:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.count = 0
        self._fh = None

    def __enter__(self) -> CaptureWriter:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = gzip.open(self.path, "wb")
        return self

    def write(self, t: float, phys: bytes, graph: bytes, static: bytes) -> None:
        self._fh.write(_HEADER.pack(t, len(phys), len(graph), len(static)) + phys + graph + static)
        self.count += 1

    def __exit__(self, *exc) -> None:
        self._fh.close()


def capture(reader, out: Path, seconds: float | None, hz: float = 60.0,
            stop: threading.Event | None = None) -> int:
    stop = stop or threading.Event()
    t0 = time.perf_counter()
    next_tick = t0
    with CaptureWriter(out) as w:
        while not stop.is_set():
            now = time.perf_counter()
            if seconds is not None and now - t0 >= seconds:
                break
            w.write(now - t0, *reader.read())
            next_tick = max(next_tick + 1 / hz, now)
            stop.wait(max(0.0, next_tick - time.perf_counter()))
    return w.count


def read_capture(path: Path) -> Iterator[tuple[float, bytes, bytes, bytes]]:
    with gzip.open(path, "rb") as fh:
        while header := fh.read(_HEADER.size):
            if len(header) < _HEADER.size:
                return                      # truncated tail (capture killed mid-write)
            t, lp, lg, ls = _HEADER.unpack(header)
            blob = fh.read(lp + lg + ls)
            if len(blob) < lp + lg + ls:
                return
            yield t, blob[:lp], blob[lp:lp + lg], blob[lp + lg:]


def replay_capture(path: Path, recorder: LapRecorder) -> None:
    for t, phys, graph, static in read_capture(path):
        recorder.feed(frame_from_pages(phys, graph, static), t)
    recorder.flush()
