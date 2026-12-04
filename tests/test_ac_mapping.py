from pathlib import Path

from helpers import ac_pages

from lapbench.sources import live_source
from lapbench.sources.ac import install
from lapbench.sources.ac.live import ACLiveSource
from lapbench.sources.ac.mapping import frame_from_pages
from lapbench.sources.ac.shm import SPageFileGraphic, SPageFilePhysics, SPageFileStatic


def test_struct_offsets():
    P, G, S = SPageFilePhysics, SPageFileGraphic, SPageFileStatic
    assert P.numberOfTyresOut.offset == 244
    assert (
        G.completedLaps.offset,
        G.iLastTime.offset,
        G.normalizedCarPosition.offset,
        G.carCoordinates.offset,
        G.isInPitLane.offset,
    ) == (132, 144, 248, 252, 276)
    assert (S.track.offset, S.trackSPlineLength.offset, S.trackConfiguration.offset) == (
        134,
        520,
        524,
    )


def test_frame_from_pages_maps_fields():
    f = frame_from_pages(
        *ac_pages(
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
    )
    assert (f.gear, f.throttle, f.brake, f.rpm, f.off_track, f.live) == (
        1,
        0.5,
        0.25,
        6000,
        True,
        True,
    )
    assert (f.completed_laps, f.last_lap_ms) == (4, 93456)
    assert abs(f.steer + 0.3) < 1e-6 and abs(f.speed - 123.4) < 1e-4
    assert (f.session.source, f.session.track, f.session.layout, f.session.car) == (
        "ac",
        "ks_brands_hatch",
        "gp",
        "ks_mazda_mx5_cup",
    )
    assert (f.session.session_type, f.session.driver) == ("practice", "Max Speed")
    assert (f.x, f.y, f.z, f.track_length) == (1, 2, 3, 3908.0)


def test_frame_none_when_ac_off():
    assert frame_from_pages(*ac_pages(status=0)) is None


def test_paused_frame_not_live():
    assert frame_from_pages(*ac_pages(status=3)).live is False


def test_reverse_and_neutral_gears():
    assert frame_from_pages(*ac_pages(status=2, gear=0)).gear == -1
    assert frame_from_pages(*ac_pages(status=2, gear=1)).gear == 0


def test_last_lap_none_when_zero():
    assert frame_from_pages(*ac_pages(status=2, iLastTime=0)).last_lap_ms is None


def test_pit_flags_and_missing_track_length():
    f = frame_from_pages(*ac_pages(status=2, isInPit=1))
    assert f.in_pit_lane and f.track_length is None and not f.off_track


def test_names_callback():
    f = frame_from_pages(
        *ac_pages(status=2, track="t", carModel="c"), names=lambda t, l, c: ("Track", "Car")
    )
    assert (f.session.track_name, f.session.car_name) == ("Track", "Car")


def test_find_ac_root_from_vdf(tmp_path, monkeypatch):
    steam, lib2 = tmp_path / "steam", tmp_path / "lib2"
    (steam / "steamapps").mkdir(parents=True)
    (lib2 / "steamapps" / "common" / "assettocorsa").mkdir(parents=True)
    escaped = str(lib2).replace("\\", "\\\\")
    (steam / "steamapps" / "libraryfolders.vdf").write_text(
        '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"C:\\nowhere"\n\t}\n'
        f'\t"1"\n\t{{\n\t\t"path"\t\t"{escaped}"\n\t}}\n}}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(install, "_steam_path", lambda: steam)
    assert install.find_ac_root() == lib2 / "steamapps" / "common" / "assettocorsa"


def test_find_ac_root_none_without_steam(monkeypatch):
    monkeypatch.setattr(install, "_steam_path", lambda: None)
    assert install.find_ac_root() is None


def test_track_dir():
    root = Path("R")
    assert install.track_dir(root, "spa", "") == root / "content" / "tracks" / "spa"
    assert install.track_dir(root, "spa", "2022") == root / "content" / "tracks" / "spa" / "2022"


def test_track_name_reads_lenient_ui_json(tmp_path):
    ui = tmp_path / "content" / "tracks" / "ks_brands_hatch" / "ui" / "gp"
    ui.mkdir(parents=True)
    (ui / "ui_track.json").write_text(
        '{"name": "Brands Hatch GP", "description": "a\tb"}', encoding="utf-8"
    )
    assert install.track_name(tmp_path, "ks_brands_hatch", "gp") == "Brands Hatch GP"
    assert install.track_name(tmp_path, "nope", "") is None


def test_car_name(tmp_path):
    ui = tmp_path / "content" / "cars" / "ks_mazda_mx5_cup" / "ui"
    ui.mkdir(parents=True)
    (ui / "ui_car.json").write_bytes('\ufeff{"name": "Mazda MX-5 Cup"}'.encode("utf-8"))
    assert install.car_name(tmp_path, "ks_mazda_mx5_cup") == "Mazda MX-5 Cup"


class FakeReader:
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
    src = ACLiveSource(reader=reader, root=tmp_path)
    f = src.poll()
    assert f.session.car_name == "Car C" and f.session.track_name is None
    src.close()
    assert reader.closed


def test_live_source_returns_none_when_reader_fails():
    class Broken:
        def read(self):
            raise OSError("no mapping")

        def close(self):
            pass

    assert ACLiveSource(reader=Broken()).poll() is None


def test_ac_live_source_registered():
    import lapbench.sources.ac  # noqa: F401  (registers the plugin)

    assert isinstance(live_source("ac"), ACLiveSource)


def test_frame_wheel_speeds():
    import pytest

    f = frame_from_pages(
        *ac_pages(
            status=2, wheelAngularSpeed=(-100, -100, -50, -50), tyreRadius=(0.3, 0.3, 0.32, 0.32)
        )
    )
    assert f.wheel_speeds == pytest.approx((108.0, 108.0, 57.6, 57.6))


def test_frame_no_wheel_speeds_without_radius():
    assert frame_from_pages(*ac_pages(status=2)).wheel_speeds is None


def test_g_forces_right_hand_corner_positive_braking_negative():
    # AC accG = (x lateral, + in left-hand corners; y vertical; z longitudinal, + accelerating)
    f = frame_from_pages(*ac_pages(status=2, accG=(-1.5, 0.2, -2.0)))
    assert abs(f.g_lat - 1.5) < 1e-6 and abs(f.g_lon + 2.0) < 1e-6
