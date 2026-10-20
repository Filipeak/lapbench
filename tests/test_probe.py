import threading
from pathlib import Path

from helpers import ac_pages, frame_to_pages, synthetic_frames
from lapbench.__main__ import build_parser
from lapbench.probe import CaptureWriter, capture, read_capture, replay_capture
from lapbench.recorder import LapRecorder, run_recorder


class FakeReader:
    def __init__(self, pages, stop, limit):
        self.pages, self.stop, self.limit, self.reads = pages, stop, limit, 0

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
    out = tmp_path / "c.acprobe.gz"
    n = capture(FakeReader(pages, stop, 10), out, seconds=None, hz=1000, stop=stop)
    recs = list(read_capture(out))
    assert n == 10 and len(recs) == 10
    assert all(r[1:] == pages for r in recs)
    assert all(b[0] >= a[0] for a, b in zip(recs, recs[1:]))


def test_replay_feeds_recorder(tmp_path):
    path = tmp_path / "laps.acprobe.gz"
    with CaptureWriter(path) as w:
        for frame, t in synthetic_frames(laps=1.2, lap_s=61.234):
            w.write(t, *frame_to_pages(frame))
    laps = []
    replay_capture(path, LapRecorder(laps.append))
    assert [l.meta.lap_time_ms for l in laps] == [61234]
    assert laps[0].meta.source == "ac" and laps[0].meta.track == "t"


class FakeSource:
    name = "fake"

    def __init__(self, frames, stop, nones=5):
        self.items = [None] * nones + [f for f, _ in frames]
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

    saved = []
    src = FakeSource(synthetic_frames(laps=1.2), stop)
    run_recorder(src, LapRecorder(saved.append), hz=60, stop=stop, sleep=fake_sleep, clock=lambda: now[0])
    assert len(saved) == 1 and abs(saved[0].meta.lap_time_ms - 60_000) <= 20
    assert min(sleeps) >= 0 and sleeps[:5] == [1.0] * 5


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

    run_recorder(Flaky(), LapRecorder(lambda lap: None), hz=60, stop=stop, sleep=lambda dt: None, clock=lambda: 0.0)
    assert len(calls) == 3


def test_cli_parses_commands():
    p = build_parser()
    a = p.parse_args(["probe", "--out", "x.gz", "--seconds", "5"])
    assert (a.command, a.out, a.seconds) == ("probe", Path("x.gz"), 5.0)
    a = p.parse_args(["--data-dir", "d", "record"])
    assert (a.command, a.source, a.data_dir) == ("record", "ac", Path("d"))
    for cmd in (["run"], ["serve"], ["demo"], ["import", "f.csv"]):
        assert p.parse_args(cmd).command == cmd[0]


def test_cli_prog_and_config_names():
    p = build_parser()
    assert p.prog == "lapbench"
    assert p.parse_args(["serve"]).config == Path("lapbench.toml")
