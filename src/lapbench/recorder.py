"""Turns a stream of live frames into finished laps. Knows nothing about any particular source."""

from __future__ import annotations

import logging
import math
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta

import numpy as np

from .analysis import integrate_distance, lap_distance
from .model import WHEELS, Lap, LapMeta, make_session_id
from .sources.base import Frame, LiveSource, SessionKey

log = logging.getLogger(__name__)

MIN_COVERAGE = 0.5  # laps covering less of the track than this are fragments (e.g. pit box -> line)
_FRAME_CHANNELS = (
    "speed",
    "x",
    "z",
    "y",
    "throttle",
    "brake",
    "steer",
    "gear",
    "rpm",
    "g_lat",
    "g_lon",
)


class _LapBuffer:
    def __init__(
        self, lap_number: int, start_observed: bool, clock0: float, timed_by_source: bool = True
    ):
        self.lap_number = lap_number
        self.start_observed = start_observed
        self.clock0 = clock0
        self.timed_by_source = (
            timed_by_source  # False: the source's lap timer also counts time before clock0
        )
        self.samples: dict[str, list] = {c: [] for c in ("time",) + _FRAME_CHANNELS + WHEELS}
        self.norm_pos: list[float] = []
        self.in_pit: list[bool] = []
        self.track_length: float | None = None
        self.cut = False
        self.teleported = False

    def jump(self, f: Frame) -> float:
        """Distance from the last sample to `f` (0 for the first)."""
        if not self.samples["x"]:
            return 0.0
        return math.hypot(f.x - self.samples["x"][-1], f.z - self.samples["z"][-1])

    def add(self, f: Frame, clock: float, teleport_m: float) -> None:
        self.teleported |= self.jump(f) > teleport_m
        self.cut |= f.off_track
        self.track_length = f.track_length if f.track_length and f.track_length > 0 else None
        s = self.samples
        s["time"].append(clock - self.clock0)
        for name in _FRAME_CHANNELS:
            s[name].append(getattr(f, name))
        for name, v in zip(WHEELS, f.wheel_speeds or (None,) * 4):
            s[name].append(v)
        self.norm_pos.append(f.norm_pos)
        self.in_pit.append(f.in_pit_lane)


class LapRecorder:
    def __init__(
        self,
        on_lap: Callable[[Lap], None],
        sample_hz: float = 60.0,
        clock_cap: float = 0.25,
        finalize_delay: float = 0.5,
        teleport_m: float = 50.0,
        gone_timeout: float = 2.0,
        now: Callable[[], datetime] = datetime.now,
        new_session_id: Callable[[str, datetime], str] = make_session_id,
    ):
        self.on_lap = on_lap
        self.sample_hz = sample_hz
        self.clock_cap = clock_cap
        self.finalize_delay = finalize_delay
        self.teleport_m = teleport_m
        self.gone_timeout = gone_timeout
        self.now = now
        self.new_session_id = new_session_id
        self._session: SessionKey | None = None
        self._session_id: str | None = None
        self._session_started: datetime | None = None
        self._prev_completed: int | None = None
        self._open: _LapBuffer | None = None
        self._pending: tuple[_LapBuffer, float, SessionKey, str, datetime] | None = None
        self._last_lap_ms: int | None = None
        self._clock = 0.0
        self._t_prev: float | None = None
        self._gone_since: float | None = None

    # -- public -------------------------------------------------------------------------------
    def feed(self, frame: Frame | None, t: float) -> None:
        if frame is None:
            self._t_prev = None
            if self._gone_since is None:
                self._gone_since = t
            elif t - self._gone_since >= self.gone_timeout and self._session is not None:
                self._end_session()
            return
        self._gone_since = None

        restarted = self._prev_completed is not None and frame.completed_laps < self._prev_completed
        if self._session is None or not frame.session.same_session(self._session) or restarted:
            self._end_session()
            self._start_session(frame)

        if not frame.live:  # paused or replay: keep the lap open, add nothing, stop the clock
            self._t_prev = t
            return
        if self._t_prev is not None:
            self._clock += min(max(t - self._t_prev, 0.0), self.clock_cap)
        self._t_prev = t
        self._last_lap_ms = frame.last_lap_ms

        if self._pending and self._clock >= self._pending[1]:
            self._finalize_pending(frame.last_lap_ms)

        if self._prev_completed is not None and frame.completed_laps > self._prev_completed:
            if self._pending:
                self._finalize_pending(frame.last_lap_ms)
            if self._open is not None:
                self._pending = (
                    self._open,
                    self._clock + self.finalize_delay,
                    self._session,
                    self._session_id,
                    self._session_started,
                )
            self._open = _LapBuffer(frame.completed_laps + 1, True, self._clock)
        elif self._open is None:
            # first frame of a session: only an out lap from the pits has an observed start
            self._open = _LapBuffer(frame.completed_laps + 1, frame.in_pit_lane, self._clock)
        elif frame.in_pit_lane and self._open.jump(frame) > self.teleport_m:
            # sent back to the pits: the lap so far never reaches the line, and what follows is an out lap
            log.info("lap %d abandoned: car returned to the pits", self._open.lap_number)
            self._open = _LapBuffer(
                frame.completed_laps + 1, True, self._clock, timed_by_source=False
            )
        self._prev_completed = frame.completed_laps
        self._open.add(frame, self._clock, self.teleport_m)

    def flush(self) -> None:
        if self._pending:
            self._finalize_pending(self._last_lap_ms)

    # -- session handling ---------------------------------------------------------------------
    def _start_session(self, frame: Frame) -> None:
        started = self.now().replace(microsecond=0)
        session_id = self.new_session_id(frame.session.source, started)
        while session_id == self._session_id:  # two sessions within one second
            started += timedelta(seconds=1)
            session_id = self.new_session_id(frame.session.source, started)
        self._session, self._session_id, self._session_started = frame.session, session_id, started
        self._prev_completed = None
        self._open = None

    def _end_session(self) -> None:
        self.flush()
        if self._open is not None and self._open.samples["time"]:
            log.info("discarding unfinished lap %d", self._open.lap_number)
        self._open = None
        self._session = None
        self._prev_completed = None

    # -- finishing a lap ----------------------------------------------------------------------
    def _finalize_pending(self, last_lap_ms: int | None) -> None:
        buf, _, session, session_id, session_started = self._pending
        self._pending = None
        lap = self._build_lap(buf, last_lap_ms, session, session_id, session_started)
        if lap is not None:
            self.on_lap(lap)

    def _build_lap(
        self,
        buf: _LapBuffer,
        last_lap_ms,
        session: SessionKey,
        session_id: str,
        session_started: datetime,
    ) -> Lap | None:
        if not buf.start_observed or len(buf.samples["time"]) < 2:
            return None
        ch = {}
        for name, vals in buf.samples.items():
            if all(v is None for v in vals):
                continue  # this source does not provide the channel
            if name == "gear":
                ch[name] = np.asarray([0 if v is None else v for v in vals], dtype=np.int64)
            else:
                ch[name] = np.asarray([np.nan if v is None else v for v in vals], dtype=float)
        length = buf.track_length
        if length:
            ch["dist"] = lap_distance(np.asarray(buf.norm_pos), length)
            if ch["dist"][-1] - ch["dist"][0] < MIN_COVERAGE * length:
                return None
        else:
            ch["dist"] = integrate_distance(ch["speed"], ch["time"])

        span = ch["time"][-1]
        official_ok = buf.timed_by_source and last_lap_ms and last_lap_ms > 0
        lap_time_ms = int(last_lap_ms) if official_ok else round(span * 1000)
        official = lap_time_ms / 1000
        if span > 0 and abs(span - official) < 0.02 * official:
            ch["time"] = ch["time"] * (official / span)

        half = (length or ch["dist"][-1]) / 2
        in_pit = np.asarray(buf.in_pit)
        meta = LapMeta(
            source=session.source,
            track=session.track,
            layout=session.layout,
            car=session.car,
            session_id=session_id,
            session_started=session_started,
            lap_number=buf.lap_number,
            lap_time_ms=lap_time_ms,
            valid=not (buf.cut or buf.teleported),
            out_lap=bool(np.any(in_pit & (ch["dist"] < half))),
            in_lap=bool(np.any(in_pit & (ch["dist"] >= half))),
            track_length=length or float(ch["dist"][-1]),
            sample_hz=self.sample_hz,
            recorded_at=self.now(),
            driver=session.driver,
            session_type=session.session_type,
            track_name=session.track_name,
            car_name=session.car_name,
        )
        return Lap(meta, ch)


def run_recorder(
    source: LiveSource,
    recorder: LapRecorder,
    hz: float,
    stop: threading.Event,
    sleep: Callable[[float], object] | None = None,
    clock: Callable[[], float] = time.perf_counter,
) -> None:
    """Poll `source` at a fixed rate until `stop` is set. Waits (1 s polls) while the sim is not running."""
    sleep = sleep or stop.wait
    period = 1.0 / hz
    next_tick = clock()
    while not stop.is_set():
        try:
            frame = source.poll()
        except Exception:
            log.exception(
                "live source %s failed; treating as not running", getattr(source, "name", "?")
            )
            frame = None
        now = clock()
        recorder.feed(frame, now)
        if frame is None:
            next_tick = now + 1.0
        else:
            next_tick = max(next_tick + period, now)  # never try to catch up after a stall
        delay = next_tick - clock()
        if delay > 0:
            sleep(delay)
    recorder.flush()
