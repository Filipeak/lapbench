"""AC pages -> canonical Frame. Every assumption about AC's values lives here.

Checked against real captures (tests/test_live_capture.py: AC 1.16.4, red_bull_rb21_s2 at
baku_2022 and ks_silverstone gp):

- steerAngle is the normalised steering input (-1..1, full lock = +-1)
- gear is offset by one (0 = R, 1 = N, 2 = 1st); AC reports N for one sample during each shift
- wheel linear speed = |wheelAngularSpeed| (rad/s) * tyreRadius (m), wheel order FL, FR, RL, RR
  (0.99-1.005 x speedKmh on straights; fronts drop to 0 when locked)
- carCoordinates x/z are in the same frame as the track's ai/fast_lane.ai
- gas includes the car's automatic throttle blips on downshifts
- accG is (lateral, + in left-hand corners; vertical; longitudinal, + accelerating) in g;
  steerAngle + = right
- isInPitLane can stay 0 on mod tracks; isInPit (in the pit box) still works
- a lap counts as cut once CUT_TYRES_OUT or more wheels are off track (AC's "two wheels on
  track"); AC counts only surfaces the track marks invalid, so tarmac run-off is never "off"
  (baku_2022 never reports any)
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
    graph_page = SPageFileGraphic.from_buffer_copy(graph)
    if graph_page.status == AC_OFF:
        return None

    phys_page = SPageFilePhysics.from_buffer_copy(phys)
    static_page = SPageFileStatic.from_buffer_copy(static)

    track = static_page.track
    layout = static_page.trackConfiguration
    car = static_page.carModel
    if names:
        track_name, car_name = names(track, layout, car)
    else:
        track_name = None
        car_name = None

    session = SessionKey(
        source="ac",
        track=track,
        layout=layout,
        car=car,
        session_type=SESSION_TYPES.get(graph_page.session, "unknown"),
        driver=f"{static_page.playerName} {static_page.playerSurname}".strip(),
        track_name=track_name,
        car_name=car_name,
    )

    x, y, z = graph_page.carCoordinates

    # Wheel speeds in km/h from angular speed (rad/s) and tyre radius (m); unknown when the static
    # page reports no tyre radii.
    radii = list(static_page.tyreRadius)
    wheel_speeds = None
    if any(radius > 0 for radius in radii):
        omegas = phys_page.wheelAngularSpeed
        wheel_speeds = tuple(abs(omega) * radius * 3.6 for omega, radius in zip(omegas, radii))

    return Frame(
        live=graph_page.status == AC_LIVE,
        session=session,
        completed_laps=graph_page.completedLaps,
        last_lap_ms=graph_page.iLastTime or None,
        in_pit_lane=bool(graph_page.isInPitLane or graph_page.isInPit),
        off_track=phys_page.numberOfTyresOut >= CUT_TYRES_OUT,
        norm_pos=graph_page.normalizedCarPosition,
        track_length=static_page.trackSPlineLength or None,
        speed=phys_page.speedKmh,
        throttle=phys_page.gas,
        brake=phys_page.brake,
        steer=phys_page.steerAngle * STEER_SCALE,
        gear=phys_page.gear - GEAR_OFFSET,
        rpm=float(phys_page.rpms),
        x=x,
        y=y,
        z=z,
        wheel_speeds=wheel_speeds,
        # AC's lateral G is + in left-hand corners; Frame's is + in right-hand ones.
        g_lat=-phys_page.accG[0],
        g_lon=phys_page.accG[2],
    )
