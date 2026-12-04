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

# Frame attributes recorded as a channel of the same name.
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
    """The samples of one lap, collected while it is being driven."""

    def __init__(
        self, lap_number: int, start_observed: bool, clock0: float, timed_by_source: bool = True
    ):
        self.lap_number = lap_number
        self.start_observed = start_observed
        self.clock0 = clock0
        # False when the source's lap timer also counts time before clock0.
        self.timed_by_source = timed_by_source

        channel_names = ("time", *_FRAME_CHANNELS, *WHEELS)
        self.samples: dict[str, list] = {name: [] for name in channel_names}
        self.norm_pos: list[float] = []
        self.in_pit: list[bool] = []

        self.track_length: float | None = None
        self.cut = False
        self.teleported = False

    def jump(self, frame: Frame) -> float:
        """Distance from the last sample to `frame` (0 for the first)."""
        if not self.samples["x"]:
            return 0.0

        dx = frame.x - self.samples["x"][-1]
        dz = frame.z - self.samples["z"][-1]
        return math.hypot(dx, dz)

    def add(self, frame: Frame, clock: float, teleport_m: float) -> None:
        self.teleported |= self.jump(frame) > teleport_m
        self.cut |= frame.off_track
        if frame.track_length and frame.track_length > 0:
            self.track_length = frame.track_length
        else:
            self.track_length = None

        samples = self.samples
        samples["time"].append(clock - self.clock0)
        for name in _FRAME_CHANNELS:
            samples[name].append(getattr(frame, name))

        wheel_speeds = frame.wheel_speeds or (None,) * 4
        for name, speed in zip(WHEELS, wheel_speeds):
            samples[name].append(speed)

        self.norm_pos.append(frame.norm_pos)
        self.in_pit.append(frame.in_pit_lane)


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
        # A lap that crossed the line, waiting finalize_delay to be built:
        # (buffer, clock time to build it at, session key, session id, session start).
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
        new_session = self._session is None or not frame.session.same_session(self._session)
        if new_session or restarted:
            self._end_session()
            self._start_session(frame)

        if not frame.live:
            # Paused or replay: keep the lap open, add nothing, stop the clock.
            self._t_prev = t
            return

        if self._t_prev is not None:
            # Advance the lap clock, never backwards and by at most clock_cap per frame, so a
            # stall in polling is not counted as driving.
            elapsed = t - self._t_prev
            self._clock += min(max(elapsed, 0.0), self.clock_cap)
        self._t_prev = t
        self._last_lap_ms = frame.last_lap_ms

        if self._pending and self._clock >= self._pending[1]:
            self._finalize_pending(frame.last_lap_ms)

        lap_number = frame.completed_laps + 1
        crossed_line = (
            self._prev_completed is not None and frame.completed_laps > self._prev_completed
        )
        if crossed_line:
            if self._pending:
                self._finalize_pending(frame.last_lap_ms)
            if self._open is not None:
                finalize_at = self._clock + self.finalize_delay
                self._pending = (
                    self._open,
                    finalize_at,
                    self._session,
                    self._session_id,
                    self._session_started,
                )
            self._open = _LapBuffer(lap_number, start_observed=True, clock0=self._clock)
        elif self._open is None:
            # First frame of a session: only an out lap from the pits has an observed start.
            self._open = _LapBuffer(
                lap_number, start_observed=frame.in_pit_lane, clock0=self._clock
            )
        elif frame.in_pit_lane and self._open.jump(frame) > self.teleport_m:
            # Sent back to the pits: the lap so far never reaches the line, and what follows is
            # an out lap.
            log.info("lap %d abandoned: car returned to the pits", self._open.lap_number)
            self._open = _LapBuffer(
                lap_number, start_observed=True, clock0=self._clock, timed_by_source=False
            )

        self._prev_completed = frame.completed_laps
        self._open.add(frame, self._clock, self.teleport_m)

    def flush(self) -> None:
        if self._pending:
            self._finalize_pending(self._last_lap_ms)

    # -- session handling ---------------------------------------------------------------------
    def _start_session(self, frame: Frame) -> None:
        source = frame.session.source
        started = self.now().replace(microsecond=0)
        session_id = self.new_session_id(source, started)

        # Two sessions started within one second would otherwise share an id.
        while session_id == self._session_id:
            started += timedelta(seconds=1)
            session_id = self.new_session_id(source, started)

        self._session = frame.session
        self._session_id = session_id
        self._session_started = started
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

        channels = {}
        for name, values in buf.samples.items():
            if all(value is None for value in values):
                # This source does not provide the channel.
                continue

            if name == "gear":
                gears = [0 if value is None else value for value in values]
                channels[name] = np.asarray(gears, dtype=np.int64)
            else:
                floats = [np.nan if value is None else value for value in values]
                channels[name] = np.asarray(floats, dtype=float)

        length = buf.track_length
        if length:
            channels["dist"] = lap_distance(np.asarray(buf.norm_pos), length)
            covered = channels["dist"][-1] - channels["dist"][0]
            if covered < MIN_COVERAGE * length:
                return None
        else:
            channels["dist"] = integrate_distance(channels["speed"], channels["time"])

        # Use the source's own lap time when it is trustworthy, and stretch the time channel to
        # match it when the two are within 2 %.
        span = channels["time"][-1]
        use_source_time = buf.timed_by_source and last_lap_ms and last_lap_ms > 0
        lap_time_ms = int(last_lap_ms) if use_source_time else round(span * 1000)
        lap_time = lap_time_ms / 1000
        if span > 0 and abs(span - lap_time) < 0.02 * lap_time:
            channels["time"] = channels["time"] * (lap_time / span)

        # Time in the pit lane during the first half makes an out lap, during the second an in lap.
        halfway = (length or channels["dist"][-1]) / 2
        in_pit = np.asarray(buf.in_pit)
        out_lap = bool(np.any(in_pit & (channels["dist"] < halfway)))
        in_lap = bool(np.any(in_pit & (channels["dist"] >= halfway)))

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
            out_lap=out_lap,
            in_lap=in_lap,
            track_length=length or float(channels["dist"][-1]),
            sample_hz=self.sample_hz,
            recorded_at=self.now(),
            driver=session.driver,
            session_type=session.session_type,
            track_name=session.track_name,
            car_name=session.car_name,
        )
        return Lap(meta, channels)


def run_recorder(
    source: LiveSource,
    recorder: LapRecorder,
    hz: float,
    stop: threading.Event,
    sleep: Callable[[float], object] | None = None,
    clock: Callable[[], float] = time.perf_counter,
) -> None:
    """Poll `source` at a fixed rate until `stop` is set.

    While the sim is not running, it waits, polling once a second.
    """
    sleep = sleep or stop.wait
    period = 1.0 / hz
    next_tick = clock()

    while not stop.is_set():
        try:
            frame = source.poll()
        except Exception:
            source_label = getattr(source, "name", "?")
            log.exception("live source %s failed; treating as not running", source_label)
            frame = None

        now = clock()
        recorder.feed(frame, now)

        if frame is None:
            next_tick = now + 1.0
        else:
            # Never try to catch up after a stall.
            next_tick = max(next_tick + period, now)

        delay = next_tick - clock()
        if delay > 0:
            sleep(delay)

    recorder.flush()
