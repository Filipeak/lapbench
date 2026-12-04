"""AC pages -> canonical Frame. Every assumption about AC's values lives here.

Checked against real captures (tests/test_live_capture.py: AC 1.16.4, red_bull_rb21_s2 at baku_2022 and
ks_silverstone gp):
- steerAngle is the normalised steering input (-1..1, full lock = +-1)
- gear is offset by one (0 = R, 1 = N, 2 = 1st); AC reports N for one sample during each shift
- wheel linear speed = |wheelAngularSpeed| (rad/s) * tyreRadius (m), wheel order FL, FR, RL, RR
  (0.99-1.005 x speedKmh on straights; fronts drop to 0 when locked)
- carCoordinates x/z are in the same frame as the track's ai/fast_lane.ai
- gas includes the car's automatic throttle blips on downshifts
- accG is (lateral, + in left-hand corners; vertical; longitudinal, + accelerating) in g; steerAngle + = right
- isInPitLane can stay 0 on mod tracks; isInPit (in the pit box) still works
- a lap counts as cut once CUT_TYRES_OUT or more wheels are off track (AC's "two wheels on track"); AC counts
  only surfaces the track marks invalid, so tarmac run-off is never "off" (baku_2022 never reports any)
"""

from __future__ import annotations

from collections.abc import Callable

from ..base import Frame, SessionKey
from .shm import AC_LIVE, AC_OFF, SESSION_TYPES, SPageFileGraphic, SPageFilePhysics, SPageFileStatic

GEAR_OFFSET = 1
STEER_SCALE = 1.0
CUT_TYRES_OUT = 3

NamesLookup = Callable[[str, str, str], tuple[str | None, str | None]]


def frame_from_pages(
    phys: bytes, graph: bytes, static: bytes, names: NamesLookup | None = None
) -> Frame | None:
    g = SPageFileGraphic.from_buffer_copy(graph)
    if g.status == AC_OFF:
        return None
    p = SPageFilePhysics.from_buffer_copy(phys)
    s = SPageFileStatic.from_buffer_copy(static)
    track, layout, car = s.track, s.trackConfiguration, s.carModel
    track_name, car_name = names(track, layout, car) if names else (None, None)
    session = SessionKey(
        source="ac",
        track=track,
        layout=layout,
        car=car,
        session_type=SESSION_TYPES.get(g.session, "unknown"),
        driver=f"{s.playerName} {s.playerSurname}".strip(),
        track_name=track_name,
        car_name=car_name,
    )
    x, y, z = g.carCoordinates
    radii = list(s.tyreRadius)
    wheels = (
        tuple(abs(w) * r * 3.6 for w, r in zip(p.wheelAngularSpeed, radii))
        if any(r > 0 for r in radii)
        else None
    )
    return Frame(
        live=g.status == AC_LIVE,
        session=session,
        completed_laps=g.completedLaps,
        last_lap_ms=g.iLastTime or None,
        in_pit_lane=bool(g.isInPitLane or g.isInPit),
        off_track=p.numberOfTyresOut >= CUT_TYRES_OUT,
        norm_pos=g.normalizedCarPosition,
        track_length=s.trackSPlineLength or None,
        speed=p.speedKmh,
        throttle=p.gas,
        brake=p.brake,
        steer=p.steerAngle * STEER_SCALE,
        gear=p.gear - GEAR_OFFSET,
        rpm=float(p.rpms),
        x=x,
        y=y,
        z=z,
        wheel_speeds=wheels,
        g_lat=-p.accG[0],
        g_lon=p.accG[2],
    )
