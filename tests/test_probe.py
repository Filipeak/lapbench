import threading
from pathlib import Path

from helpers import ac_pages, frame_to_pages, synthetic_frames

from lapbench.__main__ import build_parser
from lapbench.recorder import LapRecorder, run_recorder
from lapbench.sources.ac.probe import CaptureWriter, capture, read_capture, replay_capture


class FakeReader:
    """Returns the same pages on every read and sets `stop` on the `limit`-th read."""

    def __init__(self, pages, stop, limit):
        self.pages = pages
        self.stop = stop
        self.limit = limit
        self.reads = 0

    def read(self):
        self.reads += 1
        if self.reads >= self.limit:
            self.stop.set()
        return self.pages

    def close(self):
        pass


def test_capture_roundtrip(tmp_path):
    stop = threading.Event()
    pages = ac_pages(status=2, completedLaps=3, track="t")
    reader = FakeReader(pages, stop, 10)
    out = tmp_path / "c.acprobe.gz"

    written = capture(reader, out, seconds=None, hz=1000, stop=stop)
    records = list(read_capture(out))

    assert written == 10
    assert len(records) == 10

    # Each record is (timestamp, physics, graphics, static).
    assert all(record[1:] == pages for record in records)
    timestamps = [record[0] for record in records]
    assert all(later >= earlier for earlier, later in zip(timestamps, timestamps[1:]))


def test_replay_feeds_recorder(tmp_path):
    path = tmp_path / "laps.acprobe.gz"
    with CaptureWriter(path) as writer:
        for frame, t in synthetic_frames(laps=1.2, lap_s=61.234):
            writer.write(t, *frame_to_pages(frame))

    laps = []
    replay_capture(path, LapRecorder(laps.append))

    assert [lap.meta.lap_time_ms for lap in laps] == [61234]
    assert laps[0].meta.source == "ac"
    assert laps[0].meta.track == "t"


class FakeSource:
    """Polls `nones` times with no game running, then returns the frames, then sets `stop`."""

    name = "fake"

    def __init__(self, frames, stop, nones=5):
        no_game = [None] * nones
        self.items = no_game + [frame for frame, _ in frames]
        self.stop = stop

    def poll(self):
        if not self.items:
            self.stop.set()
            return None
        return self.items.pop(0)

    def close(self):
        pass


def test_run_recorder_waits_for_game():
    stop = threading.Event()
    now = [0.0]
    sleeps = []

    def fake_sleep(dt):
        sleeps.append(dt)
        now[0] += dt

    def fake_clock():
        return now[0]

    saved = []
    source = FakeSource(synthetic_frames(laps=1.2), stop)
    recorder = LapRecorder(saved.append)

    run_recorder(source, recorder, hz=60, stop=stop, sleep=fake_sleep, clock=fake_clock)

    assert len(saved) == 1
    assert abs(saved[0].meta.lap_time_ms - 60_000) <= 20

    assert min(sleeps) >= 0
    # While the game is not running the recorder polls once a second.
    assert sleeps[:5] == [1.0] * 5


def test_run_recorder_survives_poll_errors():
    stop = threading.Event()
    calls = []

    class Flaky:
        name = "flaky"

        def poll(self):
            calls.append(1)
            if len(calls) == 3:
                stop.set()
            raise RuntimeError("boom")

        def close(self):
            pass

    recorder = LapRecorder(lambda lap: None)

    run_recorder(
        Flaky(),
        recorder,
        hz=60,
        stop=stop,
        sleep=lambda dt: None,
        clock=lambda: 0.0,
    )

    assert len(calls) == 3


def test_cli_parses_commands():
    parser = build_parser()

    probe_args = parser.parse_args(["ac-probe", "--out", "x.gz", "--seconds", "5"])
    assert probe_args.command == "ac-probe"
    assert probe_args.out == Path("x.gz")
    assert probe_args.seconds == 5.0

    record_args = parser.parse_args(["record", "ac"])
    assert record_args.command == "record"
    assert record_args.source == "ac"

    for argv in (["serve"], ["demo"], ["import", "f.csv"]):
        assert parser.parse_args(argv).command == argv[0]


def test_cli_prog_name():
    assert build_parser().prog == "lapbench"
