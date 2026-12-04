"""Raw AC shared-memory capture ("probe") and replay.

Used to check the mapping against the real game.

File format: a gzip stream of records, each `<dIII` (t, len physics, len graphics, len static)
followed by the three page blobs. t is seconds since the capture started.
"""

from __future__ import annotations

import gzip
import struct
import threading
import time
from collections.abc import Iterator
from pathlib import Path

from ...recorder import LapRecorder
from .live import SAMPLE_HZ
from .mapping import frame_from_pages
from .shm import SharedMemoryReader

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
        header = _HEADER.pack(t, len(phys), len(graph), len(static))
        self._fh.write(header + phys + graph + static)
        self.count += 1

    def __exit__(self, *exc) -> None:
        self._fh.close()


def capture(
    reader, out: Path, seconds: float | None, hz: float = 60.0, stop: threading.Event | None = None
) -> int:
    """Write `reader`'s pages to `out` at `hz` until `seconds` pass or `stop` is set.

    Returns the number of records written.
    """
    stop = stop or threading.Event()
    started = time.perf_counter()
    next_tick = started

    with CaptureWriter(out) as writer:
        while not stop.is_set():
            now = time.perf_counter()
            elapsed = now - started
            if seconds is not None and elapsed >= seconds:
                break

            writer.write(elapsed, *reader.read())

            # Hold a steady rate, but don't try to catch up after falling behind.
            next_tick = max(next_tick + 1 / hz, now)
            stop.wait(max(0.0, next_tick - time.perf_counter()))

    return writer.count


def read_capture(path: Path) -> Iterator[tuple[float, bytes, bytes, bytes]]:
    with gzip.open(path, "rb") as fh:
        while header := fh.read(_HEADER.size):
            # A short read is a truncated tail: the capture was killed mid-write.
            if len(header) < _HEADER.size:
                return

            t, phys_size, graph_size, static_size = _HEADER.unpack(header)
            record_size = phys_size + graph_size + static_size
            blob = fh.read(record_size)
            if len(blob) < record_size:
                return

            phys = blob[:phys_size]
            graph = blob[phys_size : phys_size + graph_size]
            static = blob[phys_size + graph_size :]
            yield t, phys, graph, static


def replay_capture(path: Path, recorder: LapRecorder) -> None:
    for t, phys, graph, static in read_capture(path):
        recorder.feed(frame_from_pages(phys, graph, static), t)
    recorder.flush()


def configure_command(parser) -> None:
    parser.add_argument(
        "--out", type=Path, required=True, help="capture file, e.g. captures/first.acprobe.gz"
    )
    parser.add_argument(
        "--seconds", type=float, help="stop after this many seconds (default: Ctrl+C)"
    )


def run_command(args) -> int:
    stop = threading.Event()
    reader = SharedMemoryReader()
    print(f"capturing Assetto Corsa shared memory to {args.out} (Ctrl+C to stop)", flush=True)

    count = 0
    try:
        count = capture(reader, args.out, args.seconds, hz=SAMPLE_HZ, stop=stop)
    except KeyboardInterrupt:
        stop.set()
    finally:
        reader.close()

    summary = f": {count} records" if count else ""
    print(f"done{summary}", flush=True)
    return 0
