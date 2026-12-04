from pathlib import Path

import pytest

from lapbench.sources import importer_for
from lapbench.sources.csv_import import CsvImporter

HEADER = "time,speed,throttle,brake,steer,gear,rpm,x,y,z\n"


def _write(path, rows=600, header=HEADER):
    """Write a 10 Hz CSV lap at a steady 72 km/h (20 m/s) along the x axis."""
    lines = [header]

    for i in range(rows):
        t = i / 10
        x = 20 * t
        lines.append(f"{t},72,0.5,0,0.1,3.0,5000,{x},0,0\n")

    path.write_text("".join(lines), encoding="utf-8")
    return path


def test_csv_import_one_lap(tmp_path):
    path = _write(tmp_path / "lap.csv")

    (lap,) = CsvImporter().load(path, track="spa")

    assert lap.meta.track == "spa"
    assert lap.meta.source == "csv"
    assert lap.meta.car == "unknown"

    # 600 rows at 10 Hz end at 59.9 s, by which time 20 m/s has covered 1198 m.
    assert lap.meta.lap_time_ms == 59_900
    assert lap.meta.lap_number == 1
    assert abs(lap.channels["dist"][-1] - 1198) < 1

    assert lap.channels["gear"].dtype.kind == "i"
    assert abs(lap.meta.sample_hz - 10) < 0.01


def test_csv_import_keeps_given_dist_and_lap_time(tmp_path):
    path = tmp_path / "lap.csv"
    rows = [
        "time,dist,speed,throttle,brake,steer,gear,rpm,x,y,z",
        "0,0,1,0,0,0,1,1,0,0,0",
        "1,7,1,0,0,0,1,1,0,0,0",
    ]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    (lap,) = CsvImporter().load(path, lap_time_ms=1234)

    assert lap.channels["dist"][-1] == 7
    assert lap.meta.lap_time_ms == 1234


def test_csv_missing_channel_raises(tmp_path):
    header_without_x = "time,speed,throttle,brake,steer,gear,rpm,y,z\n"
    path = _write(tmp_path / "bad.csv", header=header_without_x)

    with pytest.raises(ValueError, match="missing columns: x"):
        CsvImporter().load(path)


def test_importer_for_picks_csv():
    # Importing the module is what registers the importer.
    import lapbench.sources.csv_import  # noqa: F401

    assert importer_for(Path("a.CSV")).name == "csv"


def test_csv_minimal_columns(tmp_path):
    path = tmp_path / "gps.csv"
    rows = [
        "time,speed,x,z",
        "0,100,0,0",
        "1,100,27.8,0",
        "2,100,55.6,0",
    ]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    (lap,) = CsvImporter().load(path)

    assert set(lap.channels) == {"time", "dist", "speed", "x", "z"}


def test_csv_g_force_columns_are_kept(tmp_path):
    path = tmp_path / "g.csv"
    rows = [
        "time,speed,x,z,g_lat,g_lon",
        "0,100,0,0,0.5,-1",
        "1,100,27.8,0,0.6,-1.1",
    ]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    (lap,) = CsvImporter().load(path)

    assert list(lap.channels["g_lat"]) == [0.5, 0.6]
    assert list(lap.channels["g_lon"]) == [-1.0, -1.1]
