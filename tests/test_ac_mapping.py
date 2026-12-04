from pathlib import Path

import pytest
from helpers import ac_pages

from lapbench.sources import live_source
from lapbench.sources.ac import install
from lapbench.sources.ac.live import ACLiveSource
from lapbench.sources.ac.mapping import frame_from_pages
from lapbench.sources.ac.shm import SPageFileGraphic, SPageFilePhysics, SPageFileStatic


def test_struct_offsets():
    assert SPageFilePhysics.numberOfTyresOut.offset == 244

    assert SPageFileGraphic.completedLaps.offset == 132
    assert SPageFileGraphic.iLastTime.offset == 144
    assert SPageFileGraphic.normalizedCarPosition.offset == 248
    assert SPageFileGraphic.carCoordinates.offset == 252
    assert SPageFileGraphic.isInPitLane.offset == 276

    assert SPageFileStatic.track.offset == 134
    assert SPageFileStatic.trackSPlineLength.offset == 520
    assert SPageFileStatic.trackConfiguration.offset == 524


def test_frame_from_pages_maps_fields():
    pages = ac_pages(
        gas=0.5,
        brake=0.25,
        gear=2,
        rpms=6000,
        steerAngle=-0.3,
        speedKmh=123.4,
        numberOfTyresOut=3,
        status=2,
        completedLaps=4,
        iLastTime=93456,
        normalizedCarPosition=0.25,
        carCoordinates=(1, 2, 3),
        session=0,
        track="ks_brands_hatch",
        trackConfiguration="gp",
        carModel="ks_mazda_mx5_cup",
        trackSPlineLength=3908.0,
        playerName="Max",
        playerSurname="Speed",
    )

    frame = frame_from_pages(*pages)

    # AC counts gears from 0 = reverse and 1 = neutral, so its 2 is first gear
    assert frame.gear == 1
    assert frame.throttle == 0.5
    assert frame.brake == 0.25
    assert frame.rpm == 6000
    # three tyres out is enough to be off track
    assert (frame.off_track, frame.live) == (True, True)
    assert frame.completed_laps == 4
    assert frame.last_lap_ms == 93456
    assert abs(frame.steer + 0.3) < 1e-6
    assert abs(frame.speed - 123.4) < 1e-4

    session = frame.session
    assert session.source == "ac"
    assert session.track == "ks_brands_hatch"
    assert session.layout == "gp"
    assert session.car == "ks_mazda_mx5_cup"
    assert session.session_type == "practice"
    assert session.driver == "Max Speed"

    assert (frame.x, frame.y, frame.z) == (1, 2, 3)
    assert frame.track_length == 3908.0


def test_frame_none_when_ac_off():
    pages = ac_pages(status=0)
    assert frame_from_pages(*pages) is None


def test_paused_frame_not_live():
    frame = frame_from_pages(*ac_pages(status=3))
    assert frame.live is False


def test_reverse_and_neutral_gears():
    # AC's gear 0 is reverse and 1 is neutral
    reverse = frame_from_pages(*ac_pages(status=2, gear=0))
    neutral = frame_from_pages(*ac_pages(status=2, gear=1))

    assert reverse.gear == -1
    assert neutral.gear == 0


def test_last_lap_none_when_zero():
    frame = frame_from_pages(*ac_pages(status=2, iLastTime=0))
    assert frame.last_lap_ms is None


def test_pit_flags_and_missing_track_length():
    frame = frame_from_pages(*ac_pages(status=2, isInPit=1))

    # being in the pit box also counts as being in the pit lane
    assert frame.in_pit_lane
    assert frame.track_length is None
    assert not frame.off_track


def test_names_callback():
    def names(track, layout, car):
        return ("Track", "Car")

    pages = ac_pages(status=2, track="t", carModel="c")

    frame = frame_from_pages(*pages, names=names)

    assert frame.session.track_name == "Track"
    assert frame.session.car_name == "Car"


def test_find_ac_root_from_vdf(tmp_path, monkeypatch):
    steam = tmp_path / "steam"
    library = tmp_path / "lib2"
    ac_dir = library / "steamapps" / "common" / "assettocorsa"
    (steam / "steamapps").mkdir(parents=True)
    ac_dir.mkdir(parents=True)

    # Steam's list of game libraries: AC is in the second one. VDF escapes backslashes.
    escaped = str(library).replace("\\", "\\\\")
    vdf = (
        '"libraryfolders"\n'
        "{\n"
        '\t"0"\n'
        "\t{\n"
        '\t\t"path"\t\t"C:\\nowhere"\n'
        "\t}\n"
        '\t"1"\n'
        "\t{\n"
        f'\t\t"path"\t\t"{escaped}"\n'
        "\t}\n"
        "}\n"
    )
    (steam / "steamapps" / "libraryfolders.vdf").write_text(vdf, encoding="utf-8")
    monkeypatch.setattr(install, "_steam_path", lambda: steam)

    assert install.find_ac_root() == ac_dir


def test_find_ac_root_none_without_steam(monkeypatch):
    monkeypatch.setattr(install, "_steam_path", lambda: None)
    assert install.find_ac_root() is None


def test_track_dir():
    root = Path("R")
    tracks = root / "content" / "tracks"

    assert install.track_dir(root, "spa", "") == tracks / "spa"
    assert install.track_dir(root, "spa", "2022") == tracks / "spa" / "2022"


def test_track_name_reads_lenient_ui_json(tmp_path):
    ui = tmp_path / "content" / "tracks" / "ks_brands_hatch" / "ui" / "gp"
    ui.mkdir(parents=True)
    # a raw tab inside a string is not strict JSON
    ui_json = '{"name": "Brands Hatch GP", "description": "a\tb"}'
    (ui / "ui_track.json").write_text(ui_json, encoding="utf-8")

    assert install.track_name(tmp_path, "ks_brands_hatch", "gp") == "Brands Hatch GP"
    assert install.track_name(tmp_path, "nope", "") is None


def test_car_name(tmp_path):
    ui = tmp_path / "content" / "cars" / "ks_mazda_mx5_cup" / "ui"
    ui.mkdir(parents=True)
    # starts with a byte order mark
    ui_json = '\ufeff{"name": "Mazda MX-5 Cup"}'
    (ui / "ui_car.json").write_bytes(ui_json.encode("utf-8"))

    assert install.car_name(tmp_path, "ks_mazda_mx5_cup") == "Mazda MX-5 Cup"


class FakeReader:
    """Stands in for the shared-memory reader: always returns the same pages."""

    def __init__(self, pages):
        self.pages = pages
        self.closed = False

    def read(self):
        return self.pages

    def close(self):
        self.closed = True


def test_live_source_polls_reader_with_names(tmp_path):
    ui = tmp_path / "content" / "cars" / "c" / "ui"
    ui.mkdir(parents=True)
    (ui / "ui_car.json").write_text('{"name": "Car C"}', encoding="utf-8")
    reader = FakeReader(ac_pages(status=2, track="t", carModel="c"))
    source = ACLiveSource(reader=reader, root=tmp_path)

    frame = source.poll()

    # the car has a ui file, the track does not
    assert frame.session.car_name == "Car C"
    assert frame.session.track_name is None

    source.close()
    assert reader.closed


def test_live_source_returns_none_when_reader_fails():
    class Broken:
        def read(self):
            raise OSError("no mapping")

        def close(self):
            pass

    source = ACLiveSource(reader=Broken())

    assert source.poll() is None


def test_ac_live_source_registered():
    import lapbench.sources.ac  # noqa: F401  (registers the plugin)

    assert isinstance(live_source("ac"), ACLiveSource)


def test_frame_wheel_speeds():
    pages = ac_pages(
        status=2,
        wheelAngularSpeed=(-100, -100, -50, -50),
        tyreRadius=(0.3, 0.3, 0.32, 0.32),
    )

    frame = frame_from_pages(*pages)

    # |angular speed| (rad/s) x radius (m) in km/h: 100 x 0.3 x 3.6 = 108
    assert frame.wheel_speeds == pytest.approx((108.0, 108.0, 57.6, 57.6))


def test_frame_no_wheel_speeds_without_radius():
    frame = frame_from_pages(*ac_pages(status=2))
    assert frame.wheel_speeds is None


def test_g_forces_right_hand_corner_positive_braking_negative():
    # AC accG = (x lateral, + in left-hand corners; y vertical; z longitudinal, + accelerating)
    frame = frame_from_pages(*ac_pages(status=2, accG=(-1.5, 0.2, -2.0)))

    assert abs(frame.g_lat - 1.5) < 1e-6
    assert abs(frame.g_lon + 2.0) < 1e-6
