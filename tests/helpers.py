"""Shared test builders."""

from datetime import datetime

import numpy as np

from lapbench.model import CHANNELS, LapMeta


def make_meta(**overrides) -> LapMeta:
    """A plausible LapMeta: lap 2 of an AC session, 60 s around a 1000 m track.

    Keyword arguments replace any of the defaults.
    """
    fields = dict(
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
    fields.update(overrides)
    return LapMeta(**fields)


def make_channels(n: int) -> dict[str, np.ndarray]:
    """Every channel as a 0..1 ramp of `n` samples, except gear, which stays in third."""
    channels = {name: np.linspace(0, 1, n) for name in CHANNELS}
    channels["gear"] = np.full(n, 3, dtype=np.int64)
    return channels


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

    Positions are in "lap units" (absolute distance / L): start_pos=0.98 starts just before the
    line. The car drives `laps` lap units in total, sampled at `hz`, one lap taking `lap_s`.

    Events, with every position in lap units:
    - pit=(a, b): the car is in the pit lane between a and b.
    - pause=(at, seconds): the game pauses at `at`; frames keep coming but are not live.
    - gone=(at, seconds): the game disappears at `at`; the source yields None instead of frames.
    - off_track_at: one frame there is off track.
    - teleport_at: one frame there is 200 m away from the circle.
    - restart_at: the session restarts and the car goes back to start_pos.

    The game shows a lap's time `last_lap_delay` seconds after the car crosses the line.
    track_length is what the frames report ("L" means the real circumference). skew:
    completed_laps changes `skew` samples after (positive) or before (negative) norm_pos wraps.
    """
    from lapbench.sources.base import SessionKey

    if session is None:
        session = SessionKey("test", "t", "", "c")

    speed_mps = L / lap_s
    # lap units per sample
    step = speed_mps / hz / L
    radius = L / (2 * np.pi)
    reported_length = L if track_length == "L" else track_length

    def completed_laps_at(position):
        return int(np.floor(position - skew * step))

    fired = set()

    def fires_now(event, at):
        """True the first time the car is at or past `at`; each event fires only once."""
        if at is not None and event not in fired and pos >= at:
            fired.add(event)
            return True
        return False

    # Where the car is. `driven` keeps counting through restarts and ends the run.
    pos = start_pos
    driven = 0.0

    # Wall-clock time, and the time spent driving, which stops while paused or gone.
    wall_t = 0.0
    drive_t = 0.0

    prev_completed = completed_laps_at(pos)

    # The lap time the game shows, and one it is about to show at drive time `publish_at`.
    last_lap_ms = None
    publish_at = None
    pending_ms = None

    # Drive time when the lap counter last went up, and whether it has gone up yet.
    last_crossing_drive_t = 0.0
    crossed_before = False

    while driven < laps:
        if pause and fires_now("pause", pause[0]):
            pause_seconds = pause[1]
            for _ in range(int(pause_seconds * hz)):
                wall_t += 1 / hz
                frame = _frame(
                    session=session,
                    live=False,
                    pos=pos,
                    completed=prev_completed,
                    last_lap_ms=last_lap_ms,
                    radius=radius,
                    speed_mps=speed_mps,
                    track_length=reported_length,
                    pit=pit,
                )
                yield frame, wall_t

        if gone and fires_now("gone", gone[0]):
            gone_seconds = gone[1]
            for _ in range(int(gone_seconds * hz)):
                wall_t += 1 / hz
                yield None, wall_t

        if restart_at is not None and fires_now("restart", restart_at):
            pos = start_pos
            prev_completed = completed_laps_at(pos)
            last_lap_ms = None
            publish_at = None
            pending_ms = None
            last_crossing_drive_t = drive_t
            crossed_before = False

        wall_t += 1 / hz
        drive_t += 1 / hz
        pos += step
        driven += step

        completed = completed_laps_at(pos)
        if completed > prev_completed:
            # Like the real game: an exact time for full laps, elapsed time for the first segment.
            if crossed_before:
                official_ms = round(lap_s * 1000)
            else:
                official_ms = round((drive_t - last_crossing_drive_t) * 1000)

            publish_at = drive_t + last_lap_delay
            pending_ms = official_ms
            last_crossing_drive_t = drive_t
            crossed_before = True
        prev_completed = completed

        if publish_at is not None and drive_t >= publish_at:
            last_lap_ms = pending_ms
            publish_at = None
            pending_ms = None

        off_track = fires_now("off", off_track_at)
        teleport = fires_now("tele", teleport_at)
        frame = _frame(
            session=session,
            live=True,
            pos=pos,
            completed=completed,
            last_lap_ms=last_lap_ms,
            radius=radius,
            speed_mps=speed_mps,
            track_length=reported_length,
            pit=pit,
            off_track=off_track,
            teleport=teleport,
        )
        yield frame, wall_t


def _frame(
    *,
    session,
    live,
    pos,
    completed,
    last_lap_ms,
    radius,
    speed_mps,
    track_length,
    pit,
    off_track=False,
    teleport=False,
):
    """The Frame for a car at `pos` (in lap units) on a circle of the given radius."""
    from lapbench.sources.base import Frame

    norm_pos = pos % 1.0
    angle = 2 * np.pi * norm_pos

    in_pit_lane = False
    if pit:
        pit_entry, pit_exit = pit
        in_pit_lane = bool(pit_entry <= pos < pit_exit)

    x_offset = 200.0 if teleport else 0.0

    return Frame(
        live=live,
        session=session,
        completed_laps=completed,
        last_lap_ms=last_lap_ms,
        in_pit_lane=in_pit_lane,
        off_track=off_track,
        norm_pos=norm_pos,
        track_length=track_length,
        speed=speed_mps * 3.6,
        throttle=1.0,
        brake=0.0,
        steer=0.1,
        gear=3,
        rpm=6000.0,
        x=radius * np.cos(angle) + x_offset,
        y=0.0,
        z=radius * np.sin(angle),
    )


def record(**scenario):
    """Feed a synthetic scenario through a LapRecorder; return the saved laps.

    `scenario` takes the keyword arguments of synthetic_frames.
    """
    from datetime import timedelta

    from lapbench.recorder import LapRecorder

    # The recorder's clock moves on by one minute every time it is read.
    first_reading = datetime(2026, 10, 20, 14, 0, 0)
    clock = (first_reading + timedelta(minutes=i) for i in range(10_000))

    laps = []
    recorder = LapRecorder(laps.append, now=lambda: next(clock))
    for frame, t in synthetic_frames(**scenario):
        recorder.feed(frame, t)
    recorder.flush()

    return laps


def _has_field(page, name):
    field_names = [field[0] for field in page._fields_]
    return name in field_names


def ac_pages(**fields) -> tuple[bytes, bytes, bytes]:
    """Build AC shared-memory pages (physics, graphics, static) with the given fields set.

    A field is set in every page that has it. Tuples and lists fill array fields.
    """
    from lapbench.sources.ac.shm import SPageFileGraphic, SPageFilePhysics, SPageFileStatic

    pages = (SPageFilePhysics(), SPageFileGraphic(), SPageFileStatic())

    for name, value in fields.items():
        targets = [page for page in pages if _has_field(page, name)]
        if not targets:
            raise KeyError(name)

        for page in targets:
            if isinstance(value, (tuple, list)):
                array = getattr(page, name)
                for index, item in enumerate(value):
                    array[index] = item
            else:
                setattr(page, name, value)

    return tuple(bytes(page) for page in pages)


def frame_to_pages(frame, track="t", car="c") -> tuple[bytes, bytes, bytes]:
    """The AC pages that would produce `frame` (used to build synthetic probe captures)."""
    return ac_pages(
        # AC status 2 is live, 3 is paused
        status=2 if frame.live else 3,
        completedLaps=frame.completed_laps,
        # AC reports "no lap time yet" as 0
        iLastTime=frame.last_lap_ms or 0,
        normalizedCarPosition=frame.norm_pos,
        carCoordinates=(frame.x, frame.y, frame.z),
        speedKmh=frame.speed,
        gas=frame.throttle,
        brake=frame.brake,
        steerAngle=frame.steer,
        # AC counts gears from 0 = reverse and 1 = neutral
        gear=frame.gear + 1,
        rpms=int(frame.rpm),
        isInPitLane=int(frame.in_pit_lane),
        numberOfTyresOut=4 if frame.off_track else 0,
        trackSPlineLength=frame.track_length or 0.0,
        track=track,
        carModel=car,
    )


def write_ai_file(path, points, lengths, side_left, side_right, junk=b"\x00" * 37):
    """Write an AC fast_lane.ai (version 7) with the given points (n, 3) and side widths.

    `junk` is appended as trailing data, which readers must ignore.
    """
    import struct

    positions = np.asarray(points, dtype=float)
    count = len(positions)

    # header: version, point count, lap time, sample count
    data = bytearray(struct.pack("<4i", 7, count, 0, 0))

    # one record per point: x, y, z, distance along the line, point id
    for index, (x, y, z) in enumerate(positions):
        data += struct.pack("<4fi", x, y, z, lengths[index], index)

    # extra data: a count, then 18 floats per point, of which [5] and [6] are the side widths
    data += struct.pack("<i", count)
    for index in range(count):
        extra = [0.0] * 18
        extra[5] = side_left[index]
        extra[6] = side_right[index]
        data += struct.pack("<18f", *extra)

    data += junk

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(data))
    return path


def circle_ai(path, r=100.0, n=720, left=4.0, right=6.0):
    """Write a fast_lane.ai for a circle of radius `r` with `n` points and constant widths."""
    angles = np.linspace(0, 2 * np.pi, n, endpoint=False)

    # AC's y axis points up, so the circle lies in the x-z plane
    points = np.c_[r * np.cos(angles), np.zeros(n), r * np.sin(angles)]
    lengths = r * angles
    side_left = np.full(n, left)
    side_right = np.full(n, right)

    return write_ai_file(path, points, lengths, side_left, side_right)
