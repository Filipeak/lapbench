"""Synthetic laps so the app can be developed and shown without a sim running.

Demo laps are stored under source "demo" so they never mix with real laps or personal bests.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable
from datetime import datetime

import numpy as np

from .. import storage
from ..analysis import loop_normals, track_edges
from ..model import Lap, describe_lap
from ..recorder import LapRecorder
from ..storage import LapStore
from . import (
    geometry_providers,
    load_plugins,
    register_command,
    register_geometry,
    register_live_source,
    register_source_info,
)
from .base import Frame, SessionKey, TrackGeometry

# The demo car's limits.
A_LAT = 12.0  # m/s^2, cornering grip
A_ACC = 5.0  # m/s^2, acceleration from low speed (fades towards top speed)
A_BRK = 12.0  # m/s^2, braking
V_TOP = 70.0  # m/s

G = 9.81  # m/s^2
DEFAULT_SAMPLE_HZ = 60.0
GEAR_TOPS = (0.0, 75.0, 110.0, 145.0, 180.0, 215.0, 260.0)  # km/h at the top of gears 1..6

STEER_RATIO = 14.0  # steering-wheel angle / road-wheel angle
WHEELBASE = 2.6  # m
LOCK_DEG = 270.0  # steering-wheel angle at full lock


def demo_ring_geometry() -> TrackGeometry:
    angle = np.linspace(0, 2 * np.pi, 2000, endpoint=False)
    x = 400 * np.cos(angle) + 120 * np.cos(3 * angle)
    z = 300 * np.sin(angle) + 80 * np.sin(2 * angle)
    center = np.column_stack([x, z])

    # 6 m to each side: a 12 m wide track.
    width_left = np.full(len(angle), 6.0)
    width_right = np.full(len(angle), 6.0)
    left, right = track_edges(center, width_left, width_right)

    length = _arc_length(center)[-1]
    return TrackGeometry(length=length, center=center, left=left, right=right, name="Demo Ring")


def _arc_length(center: np.ndarray) -> np.ndarray:
    """Cumulative distance including the closing segment: n + 1 values, last = loop length."""
    closed = np.vstack([center, center[:1]])
    segment_lengths = np.linalg.norm(np.diff(closed, axis=0), axis=1)
    return np.concatenate([[0.0], np.cumsum(segment_lengths)])


def _curvature(center: np.ndarray, s: np.ndarray, ds: np.ndarray) -> np.ndarray:
    """Signed curvature (1/m) at each centre-line point, smoothed over about 15 m.

    `s` is each point's distance along the loop and `ds` the distance on to the next point.
    """
    step = np.roll(center, -1, 0) - np.roll(center, 1, 0)
    heading = np.unwrap(np.arctan2(step[:, 1], step[:, 0]))
    curvature = np.gradient(heading, s)

    # A moving average, padded with the other end of the loop so it wraps across the line.
    window = max(3, int(15 / max(np.median(ds), 0.1)))
    padded = np.r_[curvature[-window:], curvature, curvature[:window]]
    kernel = np.ones(window) / window
    return np.convolve(padded, kernel, "same")[window:-window]


def _smooth_noise(
    s: np.ndarray, length: float, rng: np.random.Generator, terms: int = 4
) -> np.ndarray:
    """Smooth, loop-continuous noise in [-1, 1] at distances `s` along a loop of `length`."""
    noise = np.zeros_like(s)
    for _ in range(terms):
        cycles_per_lap = rng.integers(3, 10)
        amplitude = rng.uniform(0.5, 1.0)
        phase = rng.uniform(0, 2 * np.pi)
        noise += amplitude * np.sin(2 * np.pi * cycles_per_lap * s / length + phase)

    return noise / np.max(np.abs(noise))


def _zones(mask: np.ndarray) -> list[tuple[int, int]]:
    """(first, last) index of every run of True in `mask`."""
    edges = np.diff(np.r_[0, mask.astype(int), 0])
    firsts = np.where(edges == 1)[0]
    lasts = np.where(edges == -1)[0] - 1
    return list(zip(firsts, lasts))


def _passes(v_lim: np.ndarray, ds: np.ndarray, a_brk: np.ndarray) -> np.ndarray:
    """Speed profile on a loop under a corner speed limit, acceleration and braking.

    Acceleration is applied in a forward sweep and braking in a backward one. Each sweep goes round
    the loop twice so the limits carry across the line.
    """
    v = v_lim.copy()
    n = len(v)

    for _ in range(2):
        for i in range(1, 2 * n):
            here = i % n
            behind = (i - 1) % n
            accel = A_ACC * (1 - 0.6 * v[behind] / V_TOP)
            reachable = np.sqrt(v[behind] ** 2 + 2 * accel * ds[behind])
            v[here] = min(v[here], reachable)

        for i in range(2 * n - 2, -1, -1):
            here = i % n
            ahead = (i + 1) % n
            can_stop_from = np.sqrt(v[ahead] ** 2 + 2 * a_brk[here] * ds[here])
            v[here] = min(v[here], can_stop_from)

    return v


class _LapProfile:
    """One lap's driving, sampled on the centre-line points.

    Holds speed, pedals, steering, G, racing-line offset and wheel slip.
    """

    def __init__(self, s: np.ndarray, ds: np.ndarray, curvature: np.ndarray, length: float, rng):
        # The fastest speed the grip allows in each corner, varied a little from lap to lap.
        corner_speed = np.sqrt(A_LAT / np.maximum(np.abs(curvature), 1e-4))
        corner_variation = 1 + 0.05 * _smooth_noise(s, length, rng)
        v_limit = np.minimum(corner_speed * corner_variation, V_TOP)

        # Varying the braking effort moves the braking points by about ±25 m.
        a_brake = A_BRK * (1 + 0.25 * _smooth_noise(s, length, rng))

        self.v = _passes(v_limit, ds, a_brake)
        # dv/dt = v dv/ds
        accel = np.gradient(self.v**2 / 2, s)

        braking_effort = np.clip(-accel / A_BRK, 0, 1)
        self.brake = braking_effort * self._trail_release(s, accel)
        self.throttle = np.where(accel < -0.5, 0.0, self._throttle(s, accel))

        road_wheel_deg = np.degrees(np.arctan(WHEELBASE * curvature))
        self.steer = np.clip(road_wheel_deg * STEER_RATIO / LOCK_DEG, -1, 1)

        # g_lat is + in right-hand corners, like the steering.
        self.g_lat = self.v**2 * curvature / G
        self.g_lon = accel / G

        # Metres off the centre line.
        self.offset = 2.5 * _smooth_noise(s, length, rng)
        self.wheel_ratio = self._wheel_ratios(s, length, rng)

    def _wheel_ratios(self, s, length, rng) -> np.ndarray:
        """Wheel speed / car speed, shape (4, n), wheels in the order FL FR RL RR.

        Close to 1 everywhere, with occasional front lock-ups and some rear wheelspin.
        """
        jitter = np.vstack([_smooth_noise(s, length, rng) for _ in range(4)])
        ratios = 1 + 0.004 * jitter

        # Lock a front wheel (left, right or both) in about a third of the heavy braking zones.
        lockup_choices = ([0], [1], [0, 1])
        for first, last in _zones(self.brake > 0.85):
            if rng.random() >= 0.35:
                continue

            middle = (s[first] + s[last]) / 2
            # About 15 m long.
            dip = np.exp(-(((s - middle) / 7.5) ** 2))

            locked_wheels = lockup_choices[rng.integers(0, 3)]
            for wheel in locked_wheels:
                # Dips the ratio to 0.45-0.7.
                ratios[wheel] -= rng.uniform(0.3, 0.55) * dip

        # Rear wheelspin when going to full throttle at low speed.
        for first, _ in _zones((self.throttle > 0.9) & (self.v < 25)):
            spin_center = s[first] + 10
            bump = np.exp(-(((s - spin_center) / 10) ** 2))
            ratios[2:] += rng.uniform(0.04, 0.12) * bump

        return ratios

    def _trail_release(self, s, accel):
        """Bleed the brake off linearly over the last 25 m before each speed minimum.

        This is trail braking: at the minimum the brake is down to 15% of what it would be.
        """
        factor = np.ones_like(s)

        previous_v = np.roll(self.v, 1)
        next_v = np.roll(self.v, -1)
        minima = np.where((self.v <= previous_v) & (self.v < next_v))[0]

        for minimum in minima:
            to_minimum = s[minimum] - s
            near = (to_minimum >= 0) & (to_minimum < 25)
            release = 0.15 + 0.85 * to_minimum[near] / 25
            factor[near] = np.minimum(factor[near], release)

        return factor

    def _throttle(self, s, accel):
        """Throttle position, before it is cut wherever the car brakes.

        Part throttle holds speed through a corner. Once accelerating, the throttle goes from 40% to
        full over the first 30 m.
        """
        throttle = np.full_like(s, 0.35)
        accelerating = accel > 0.3

        start = None
        for i, on in enumerate(accelerating):
            if not on:
                start = None
                continue

            if start is None:
                start = s[i]
            throttle[i] = min(1.0, 0.4 + 0.6 * (s[i] - start) / 30)

        return throttle


def _telemetry_table(profile: _LapProfile, center: np.ndarray, normals: np.ndarray) -> np.ndarray:
    """One row per centre-line point, with the columns DemoLiveSource._frame unpacks.

    The columns are v, throttle, brake, steer, x, z (on the racing line), g_lat, g_lon and the four
    wheel / car speed ratios.
    """
    racing_line = center + profile.offset[:, None] * normals
    columns = [
        profile.v,
        profile.throttle,
        profile.brake,
        profile.steer,
        racing_line,
        profile.g_lat,
        profile.g_lon,
        profile.wheel_ratio.T,
    ]
    return np.column_stack(columns)


class DemoLiveSource:
    name = "demo"

    def __init__(
        self,
        geometry: TrackGeometry,
        laps: int = 5,
        hz: float = DEFAULT_SAMPLE_HZ,
        seed: int = 0,
        track: str = "demo_ring",
        layout: str = "",
    ):
        self.geometry = geometry
        self.laps = laps
        self.hz = hz
        self.sample_hz = hz
        self.length = geometry.length

        center = geometry.center
        self._s_pts = _arc_length(center)[:-1]
        self._s_list = self._s_pts.tolist()
        self._normals = loop_normals(center)
        ds = np.diff(np.r_[self._s_pts, self.length])
        curvature = _curvature(center, self._s_pts, ds)

        # Table 0 drives the run-up to the first line crossing, then there is one table per lap.
        rng = np.random.default_rng(seed)
        self._tables = []
        for _ in range(laps + 1):
            profile = _LapProfile(self._s_pts, ds, curvature, self.length, rng)
            self._tables.append(_telemetry_table(profile, center, self._normals))

        self.session = SessionKey(
            source="demo",
            track=track,
            layout=layout,
            car="demo_car",
            session_type="practice",
            driver="Demo",
            track_name=geometry.name,
            car_name="Demo Car",
        )

        self.t = 0.0
        # Start just before the line so lap 2's start is observed.
        self._s = self.length - 5.0
        self._completed = 0
        self._last_cross_t = 0.0
        self._last_lap_ms: int | None = None
        self._gear = 1
        self._tail = 0

    def _row(self, table: np.ndarray, s: float) -> np.ndarray:
        """Interpolate `table` linearly at distance `s` along the lap."""
        points = self._s_list
        before = bisect_right(points, s) - 1
        after = (before + 1) % len(points)

        # After the last point comes the line again, at s = length.
        s_after = points[after] if after else self.length
        weight = (s - points[before]) / (s_after - points[before])
        return table[before] * (1 - weight) + table[after] * weight

    def _current_table(self) -> np.ndarray:
        """The table for the lap being driven; the last lap's table also drives the tail."""
        return self._tables[min(self._completed, self.laps)]

    def poll(self) -> Frame | None:
        if self._completed > self.laps:
            self._tail += 1
            # One more second of frames lets the recorder finalise the last lap.
            if self._tail > self.hz:
                return None

        dt = 1.0 / self.hz
        v = float(self._row(self._current_table(), self._s)[0])
        s_new = self._s + v * dt
        self.t += dt

        if s_new >= self.length:
            # When, within this step, the car crossed the line.
            t_cross = self.t - dt + (self.length - self._s) / max(v, 0.1)
            self._last_lap_ms = round((t_cross - self._last_cross_t) * 1000)
            self._last_cross_t = t_cross
            self._completed += 1
            s_new -= self.length

        self._s = s_new
        row = self._row(self._current_table(), self._s)
        return self._frame(row)

    def _frame(self, row: np.ndarray) -> Frame:
        v, throttle, brake, steer, x, z, g_lat, g_lon, *ratios = (float(value) for value in row)
        kmh = v * 3.6

        # Shift up past the top of a gear; shift down 15 km/h below the top of the gear below.
        while self._gear < 6 and kmh > GEAR_TOPS[self._gear]:
            self._gear += 1
        while self._gear > 1 and kmh < GEAR_TOPS[self._gear - 1] - 15:
            self._gear -= 1

        # 7900 rpm at the top of each gear, kept within 2500-8000.
        rpm = float(np.clip(7900 * kmh / GEAR_TOPS[self._gear], 2500, 8000))
        wheel_speeds = tuple(ratio * kmh for ratio in ratios)

        return Frame(
            live=True,
            session=self.session,
            completed_laps=self._completed,
            last_lap_ms=self._last_lap_ms,
            in_pit_lane=False,
            off_track=False,
            norm_pos=self._s / self.length,
            track_length=self.length,
            speed=kmh,
            throttle=throttle,
            brake=brake,
            steer=steer,
            gear=self._gear,
            rpm=rpm,
            x=x,
            y=0.0,
            z=z,
            wheel_speeds=wheel_speeds,
            g_lat=g_lat,
            g_lon=g_lon,
        )

    def close(self) -> None:
        pass


class DemoGeometryProvider:
    """demo_ring is built in; any other track borrows geometry from whichever source knows it."""

    def get(self, track: str, layout: str) -> TrackGeometry | None:
        if track == "demo_ring":
            return demo_ring_geometry()

        load_plugins()
        for source, provider in geometry_providers():
            if source == "demo":
                continue

            geometry = provider.get(track, layout)
            if geometry is not None:
                return geometry

        return None


def generate_demo_laps(
    store: LapStore,
    laps: int = 5,
    track: str = "demo_ring",
    layout: str = "",
    seed: int = 0,
    now: Callable[[], datetime] = datetime.now,
) -> list[Lap]:
    geometry = DemoGeometryProvider().get(track, layout)
    if geometry is None:
        raise ValueError(f"no track geometry for {track!r} {layout!r}")

    source = DemoLiveSource(geometry, laps, DEFAULT_SAMPLE_HZ, seed, track, layout)
    saved: list[Lap] = []

    def on_lap(lap: Lap) -> None:
        store.save(lap)
        saved.append(lap)

    recorder = LapRecorder(
        on_lap, sample_hz=source.sample_hz, now=now, new_session_id=store.new_session_id
    )
    while (frame := source.poll()) is not None:
        recorder.feed(frame, source.t)
    recorder.flush()

    return saved


def configure_command(parser) -> None:
    parser.add_argument("--laps", type=int, default=5)
    parser.add_argument(
        "--track",
        default="demo_ring",
        help="demo_ring, or any track another source has geometry for",
    )
    parser.add_argument("--layout", default="")
    parser.add_argument("--seed", type=int, default=0)


def run_command(args) -> int:
    store = LapStore(storage.DATA_DIR)
    laps = generate_demo_laps(
        store,
        laps=args.laps,
        track=args.track,
        layout=args.layout,
        seed=args.seed,
    )

    for lap in laps:
        print(describe_lap(lap), flush=True)
    print(f"{len(laps)} demo laps saved to {storage.DATA_DIR}", flush=True)
    return 0


register_command(
    "demo", 'generate synthetic demo laps (source "Demo")', configure_command, run_command
)
register_source_info("demo", "Demo")
register_live_source("demo")(lambda: DemoLiveSource(demo_ring_geometry()))
register_geometry("demo")(DemoGeometryProvider)
