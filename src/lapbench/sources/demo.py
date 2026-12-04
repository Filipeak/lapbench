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

A_LAT, A_ACC, A_BRK, V_TOP = 12.0, 5.0, 12.0, 70.0  # m/s^2, m/s^2, m/s^2, m/s
G = 9.81
DEFAULT_SAMPLE_HZ = 60.0
GEAR_TOPS = (0.0, 75.0, 110.0, 145.0, 180.0, 215.0, 260.0)  # km/h at the top of gears 1..6
STEER_RATIO, WHEELBASE, LOCK_DEG = 14.0, 2.6, 270.0


def demo_ring_geometry() -> TrackGeometry:
    th = np.linspace(0, 2 * np.pi, 2000, endpoint=False)
    center = np.column_stack(
        [400 * np.cos(th) + 120 * np.cos(3 * th), 300 * np.sin(th) + 80 * np.sin(2 * th)]
    )
    left, right = track_edges(center, np.full(len(th), 6.0), np.full(len(th), 6.0))
    return TrackGeometry(
        length=_arc_length(center)[-1], center=center, left=left, right=right, name="Demo Ring"
    )


def _arc_length(center: np.ndarray) -> np.ndarray:
    """Cumulative distance including the closing segment: n + 1 values, last = loop length."""
    closed = np.vstack([center, center[:1]])
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(closed, axis=0), axis=1))])


def _smooth_noise(
    s: np.ndarray, length: float, rng: np.random.Generator, terms: int = 4
) -> np.ndarray:
    """Smooth, loop-continuous noise in [-1, 1]."""
    out = np.zeros_like(s)
    for _ in range(terms):
        f = rng.integers(3, 10)
        out += rng.uniform(0.5, 1.0) * np.sin(
            2 * np.pi * f * s / length + rng.uniform(0, 2 * np.pi)
        )
    return out / np.max(np.abs(out))


def _zones(mask: np.ndarray) -> list[tuple[int, int]]:
    """(first, last) index of every run of True in `mask`."""
    edges = np.diff(np.r_[0, mask.astype(int), 0])
    return list(zip(np.where(edges == 1)[0], np.where(edges == -1)[0] - 1))


def _passes(v_lim: np.ndarray, ds: np.ndarray, a_brk: np.ndarray) -> np.ndarray:
    """Speed profile under a corner limit, accel limit (forward) and brake limit (backward), on a loop."""
    v = v_lim.copy()
    n = len(v)
    for _ in range(2):
        for i in range(1, 2 * n):
            j, k = i % n, (i - 1) % n
            a = A_ACC * (1 - 0.6 * v[k] / V_TOP)
            v[j] = min(v[j], np.sqrt(v[k] ** 2 + 2 * a * ds[k]))
        for i in range(2 * n - 2, -1, -1):
            j, k = i % n, (i + 1) % n
            v[j] = min(v[j], np.sqrt(v[k] ** 2 + 2 * a_brk[j] * ds[j]))
    return v


class _LapProfile:
    """Speed, pedals, steering, racing-line offset and wheel slip sampled on the centre-line points."""

    def __init__(self, s: np.ndarray, ds: np.ndarray, curvature: np.ndarray, length: float, rng):
        corner = np.sqrt(A_LAT / np.maximum(np.abs(curvature), 1e-4))
        v_lim = np.minimum(corner * (1 + 0.05 * _smooth_noise(s, length, rng)), V_TOP)
        a_brk = A_BRK * (1 + 0.25 * _smooth_noise(s, length, rng))  # moves braking points ~±25 m
        self.v = _passes(v_lim, ds, a_brk)
        accel = np.gradient(self.v**2 / 2, s)  # dv/dt = v dv/ds
        self.brake = np.clip(-accel / A_BRK, 0, 1) * self._trail_release(s, accel)
        self.throttle = np.where(accel < -0.5, 0.0, self._throttle(s, accel))
        self.steer = np.clip(
            np.degrees(np.arctan(WHEELBASE * curvature)) * STEER_RATIO / LOCK_DEG, -1, 1
        )
        self.g_lat = self.v**2 * curvature / G  # + in right-hand corners, like the steering
        self.g_lon = accel / G
        self.offset = 2.5 * _smooth_noise(s, length, rng)
        self.wheel_ratio = self._wheel_ratios(s, length, rng)

    def _wheel_ratios(self, s, length, rng) -> np.ndarray:
        """(4, n) wheel speed / car speed, FL FR RL RR: ~1, occasional front lock-ups, some rear wheelspin."""
        ratios = 1 + 0.004 * np.vstack([_smooth_noise(s, length, rng) for _ in range(4)])
        for first, last in _zones(self.brake > 0.85):
            if rng.random() < 0.35:
                bump = np.exp(-(((s - (s[first] + s[last]) / 2) / 7.5) ** 2))  # ~15 m long
                for w in ([0], [1], [0, 1])[rng.integers(0, 3)]:
                    ratios[w] -= rng.uniform(0.3, 0.55) * bump  # dips to 0.45-0.7
        for first, _ in _zones((self.throttle > 0.9) & (self.v < 25)):
            bump = np.exp(-(((s - (s[first] + 10)) / 10) ** 2))
            ratios[2:] += rng.uniform(0.04, 0.12) * bump  # rear wheelspin
        return ratios

    def _trail_release(self, s, accel):
        """Bleed the brake off linearly over the last 25 m before each speed minimum (trail braking)."""
        factor = np.ones_like(s)
        minima = np.where((self.v <= np.roll(self.v, 1)) & (self.v < np.roll(self.v, -1)))[0]
        for m in minima:
            near = (s[m] - s >= 0) & (s[m] - s < 25)
            factor[near] = np.minimum(factor[near], 0.15 + 0.85 * (s[m] - s[near]) / 25)
        return factor

    def _throttle(self, s, accel):
        out = np.full_like(s, 0.35)  # holding speed through a corner
        accelerating = accel > 0.3
        start = None
        for i, on in enumerate(accelerating):
            if on and start is None:
                start = s[i]
            if not on:
                start = None
            elif start is not None:
                out[i] = min(1.0, 0.4 + 0.6 * (s[i] - start) / 30)
        return out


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
        self.geometry, self.laps, self.hz = geometry, laps, hz
        self.sample_hz = hz
        self.length = geometry.length
        center = geometry.center
        self._s_pts = _arc_length(center)[:-1]
        self._normals = loop_normals(center)
        ds = np.diff(np.r_[self._s_pts, self.length])
        heading = np.unwrap(
            np.arctan2(*(np.roll(center, -1, 0) - np.roll(center, 1, 0))[:, ::-1].T)
        )
        curvature = np.gradient(heading, self._s_pts)
        win = max(3, int(15 / max(np.median(ds), 0.1)))  # smooth over ~15 m
        curvature = np.convolve(
            np.r_[curvature[-win:], curvature, curvature[:win]], np.ones(win) / win, "same"
        )[win:-win]
        rng = np.random.default_rng(seed)
        profiles = [
            _LapProfile(self._s_pts, ds, curvature, self.length, rng) for _ in range(laps + 1)
        ]
        # one row per centre-line point: v, throttle, brake, steer, x, z (racing line already offset),
        # then g_lat, g_lon and the four wheel / car speed ratios
        self._tables = [
            np.column_stack(
                [
                    p.v,
                    p.throttle,
                    p.brake,
                    p.steer,
                    center + p.offset[:, None] * self._normals,
                    p.g_lat,
                    p.g_lon,
                    p.wheel_ratio.T,
                ]
            )
            for p in profiles
        ]
        self._s_list = self._s_pts.tolist()
        self.session = SessionKey(
            "demo",
            track,
            layout,
            "demo_car",
            "practice",
            "Demo",
            track_name=geometry.name,
            car_name="Demo Car",
        )
        self.t = 0.0
        self._s = self.length - 5.0  # start just before the line so lap 2's start is observed
        self._completed = 0
        self._last_cross_t = 0.0
        self._last_lap_ms: int | None = None
        self._gear = 1
        self._tail = 0

    def _row(self, table: np.ndarray, s: float) -> np.ndarray:
        n = len(self._s_list)
        i = bisect_right(self._s_list, s) - 1
        j = (i + 1) % n
        s1 = self._s_list[j] if j else self.length
        w = (s - self._s_list[i]) / (s1 - self._s_list[i])
        return table[i] * (1 - w) + table[j] * w

    def poll(self) -> Frame | None:
        if self._completed > self.laps:
            self._tail += 1
            if self._tail > self.hz:  # one more second of frames lets the recorder finalise
                return None
        dt = 1.0 / self.hz
        v = float(self._row(self._tables[min(self._completed, self.laps)], self._s)[0])
        s_new = self._s + v * dt
        self.t += dt
        if s_new >= self.length:
            t_cross = self.t - dt + (self.length - self._s) / max(v, 0.1)
            self._last_lap_ms = round((t_cross - self._last_cross_t) * 1000)
            self._last_cross_t = t_cross
            self._completed += 1
            s_new -= self.length
        self._s = s_new
        return self._frame(self._row(self._tables[min(self._completed, self.laps)], self._s))

    def _frame(self, row: np.ndarray) -> Frame:
        v, throttle, brake, steer, x, z, g_lat, g_lon, *ratios = (float(c) for c in row)
        kmh = v * 3.6
        while self._gear < 6 and kmh > GEAR_TOPS[self._gear]:
            self._gear += 1
        while self._gear > 1 and kmh < GEAR_TOPS[self._gear - 1] - 15:
            self._gear -= 1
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
            rpm=float(np.clip(7900 * kmh / GEAR_TOPS[self._gear], 2500, 8000)),
            x=x,
            y=0.0,
            z=z,
            wheel_speeds=tuple(r * kmh for r in ratios),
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
            if source != "demo" and (geometry := provider.get(track, layout)) is not None:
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
    laps = generate_demo_laps(
        LapStore(storage.DATA_DIR),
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
