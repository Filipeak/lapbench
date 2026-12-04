"""Shared test builders."""

from datetime import datetime

import numpy as np

from lapbench.model import CHANNELS, LapMeta


def make_meta(**kw) -> LapMeta:
    base = dict(
        source="ac",
        track="t",
        layout="",
        car="c1",
        session_id="ac-20261020-143200",
        session_started=datetime(2026, 10, 20, 14, 32, 0),
        lap_number=2,
        lap_time_ms=60_000,
        valid=True,
        out_lap=False,
        in_lap=False,
        track_length=1000.0,
        sample_hz=60.0,
        recorded_at=datetime(2026, 10, 20, 14, 34, 0),
    )
    base.update(kw)
    return LapMeta(**base)


def make_channels(n: int) -> dict[str, np.ndarray]:
    ch = {name: np.linspace(0, 1, n) for name in CHANNELS}
    ch["gear"] = np.full(n, 3, dtype=np.int64)
    return ch


def synthetic_frames(
    start_pos=0.98,
    laps=1.3,
    hz=60,
    L=1000.0,
    lap_s=60.0,
    pit=None,
    off_track_at=None,
    pause=None,
    gone=None,
    teleport_at=None,
    restart_at=None,
    last_lap_delay=0.3,
    track_length="L",
    skew=0,
    session=None,
):
    """Yield (frame, t) for a car lapping a circle of circumference L at constant speed.

    Positions are in "lap units" (absolute distance / L): start_pos=0.98 starts just before the line.
    pit=(a, b): in the pit lane between those lap units. pause/gone=(at, seconds). skew: completed_laps
    changes `skew` samples after (positive) or before (negative) norm_pos wraps.
    """
    from lapbench.sources.base import Frame, SessionKey

    session = session or SessionKey("test", "t", "", "c")
    v = L / lap_s  # m/s
    step = v / hz / L  # lap units per sample
    r = L / (2 * np.pi)
    tl = L if track_length == "L" else track_length
    s, driven, t, drive_t = start_pos, 0.0, 0.0, 0.0
    prev_completed = int(np.floor(s - skew * step))
    last_inc_drive_t, last_lap_ms, pending, had_inc = 0.0, None, None, False
    done = set()

    def once(name, at):
        if at is not None and name not in done and s >= at:
            done.add(name)
            return True
        return False

    while driven < laps:
        if pause and once("pause", pause[0]):
            for _ in range(int(pause[1] * hz)):
                t += 1 / hz
                yield (
                    _frame(Frame, session, False, s, prev_completed, last_lap_ms, r, v, tl, pit),
                    t,
                )
        if gone and once("gone", gone[0]):
            for _ in range(int(gone[1] * hz)):
                t += 1 / hz
                yield None, t
        if restart_at is not None and once("restart", restart_at):
            s = start_pos
            prev_completed = int(np.floor(s - skew * step))
            last_lap_ms, pending, last_inc_drive_t, had_inc = None, None, drive_t, False
        t += 1 / hz
        drive_t += 1 / hz
        s += step
        driven += step
        completed = int(np.floor(s - skew * step))
        if completed > prev_completed:
            # like the real game: an exact time for full laps, elapsed time for the first segment
            official = (
                round(lap_s * 1000) if had_inc else round((drive_t - last_inc_drive_t) * 1000)
            )
            pending = (drive_t + last_lap_delay, official)
            last_inc_drive_t, had_inc = drive_t, True
        prev_completed = completed
        if pending and drive_t >= pending[0]:
            last_lap_ms, pending = pending[1], None
        f = _frame(
            Frame,
            session,
            True,
            s,
            completed,
            last_lap_ms,
            r,
            v,
            tl,
            pit,
            off_track=once("off", off_track_at),
            teleport=once("tele", teleport_at),
        )
        yield f, t


def _frame(
    Frame, session, live, s, completed, last_lap_ms, r, v, tl, pit, off_track=False, teleport=False
):
    ang = 2 * np.pi * (s % 1.0)
    return Frame(
        live=live,
        session=session,
        completed_laps=completed,
        last_lap_ms=last_lap_ms,
        in_pit_lane=bool(pit and pit[0] <= s < pit[1]),
        off_track=off_track,
        norm_pos=s % 1.0,
        track_length=tl,
        speed=v * 3.6,
        throttle=1.0,
        brake=0.0,
        steer=0.1,
        gear=3,
        rpm=6000.0,
        x=r * np.cos(ang) + (200.0 if teleport else 0.0),
        y=0.0,
        z=r * np.sin(ang),
    )


def record(**scenario):
    """Feed a synthetic scenario through a LapRecorder; return the saved laps."""
    from datetime import timedelta

    from lapbench.recorder import LapRecorder

    clock = iter(datetime(2026, 10, 20, 14, 0, 0) + timedelta(minutes=i) for i in range(10_000))
    laps = []
    rec = LapRecorder(laps.append, now=lambda: next(clock))
    for frame, t in synthetic_frames(**scenario):
        rec.feed(frame, t)
    rec.flush()
    return laps


def ac_pages(**fields) -> tuple[bytes, bytes, bytes]:
    """Build AC shared-memory pages (physics, graphics, static) with the given fields set."""
    from lapbench.sources.ac.shm import SPageFileGraphic, SPageFilePhysics, SPageFileStatic

    pages = (SPageFilePhysics(), SPageFileGraphic(), SPageFileStatic())
    for name, value in fields.items():
        targets = [p for p in pages if any(f[0] == name for f in p._fields_)]
        if not targets:
            raise KeyError(name)
        for page in targets:
            if isinstance(value, (tuple, list)):
                arr = getattr(page, name)
                for i, v in enumerate(value):
                    arr[i] = v
            else:
                setattr(page, name, value)
    return tuple(bytes(p) for p in pages)


def frame_to_pages(frame, track="t", car="c") -> tuple[bytes, bytes, bytes]:
    """The AC pages that would produce `frame` (used to build synthetic probe captures)."""
    return ac_pages(
        status=2 if frame.live else 3,
        completedLaps=frame.completed_laps,
        iLastTime=frame.last_lap_ms or 0,
        normalizedCarPosition=frame.norm_pos,
        carCoordinates=(frame.x, frame.y, frame.z),
        speedKmh=frame.speed,
        gas=frame.throttle,
        brake=frame.brake,
        steerAngle=frame.steer,
        gear=frame.gear + 1,
        rpms=int(frame.rpm),
        isInPitLane=int(frame.in_pit_lane),
        numberOfTyresOut=4 if frame.off_track else 0,
        trackSPlineLength=frame.track_length or 0.0,
        track=track,
        carModel=car,
    )


def write_ai_file(path, points, lengths, side_left, side_right, junk=b"\x00" * 37):
    """Write an AC fast_lane.ai (version 7) with the given points (n,3) and side widths."""
    import struct

    pts = np.asarray(points, dtype=float)
    n = len(pts)
    out = bytearray(struct.pack("<4i", 7, n, 0, 0))
    for i, (x, y, z) in enumerate(pts):
        out += struct.pack("<4fi", x, y, z, lengths[i], i)
    out += struct.pack("<i", n)
    for i in range(n):
        extra = [0.0] * 18
        extra[5], extra[6] = side_left[i], side_right[i]
        out += struct.pack("<18f", *extra)
    out += junk
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(out))
    return path


def circle_ai(path, r=100.0, n=720, left=4.0, right=6.0):
    ang = np.linspace(0, 2 * np.pi, n, endpoint=False)
    pts = np.c_[r * np.cos(ang), np.zeros(n), r * np.sin(ang)]
    return write_ai_file(path, pts, r * ang, np.full(n, left), np.full(n, right))
