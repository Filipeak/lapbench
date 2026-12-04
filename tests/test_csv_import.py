from pathlib import Path

import pytest

from lapbench.sources import importer_for
from lapbench.sources.csv_import import CsvImporter

HEADER = "time,speed,throttle,brake,steer,gear,rpm,x,y,z\n"


def _write(path, rows=600, header=HEADER):
    lines = [header]
    for i in range(rows):
        t = i / 10
        lines.append(f"{t},72,0.5,0,0.1,3.0,5000,{20 * t},0,0\n")
    path.write_text("".join(lines), encoding="utf-8")
    return path


def test_csv_import_one_lap(tmp_path):
    (lap,) = CsvImporter().load(_write(tmp_path / "lap.csv"), track="spa")
    assert lap.meta.track == "spa" and lap.meta.source == "csv" and lap.meta.car == "unknown"
    assert lap.meta.lap_time_ms == 59_900 and lap.meta.lap_number == 1
    assert abs(lap.channels["dist"][-1] - 1198) < 1
    assert lap.channels["gear"].dtype.kind == "i" and abs(lap.meta.sample_hz - 10) < 0.01


def test_csv_import_keeps_given_dist_and_lap_time(tmp_path):
    p = tmp_path / "lap.csv"
    p.write_text(
        "time,dist,speed,throttle,brake,steer,gear,rpm,x,y,z\n0,0,1,0,0,0,1,1,0,0,0\n1,7,1,0,0,0,1,1,0,0,0\n",
        encoding="utf-8",
    )
    (lap,) = CsvImporter().load(p, lap_time_ms=1234)
    assert lap.channels["dist"][-1] == 7 and lap.meta.lap_time_ms == 1234


def test_csv_missing_channel_raises(tmp_path):
    with pytest.raises(ValueError, match="missing columns: x"):
        CsvImporter().load(
            _write(tmp_path / "bad.csv", header="time,speed,throttle,brake,steer,gear,rpm,y,z\n")
        )


def test_importer_for_picks_csv():
    import lapbench.sources.csv_import  # noqa: F401

    assert importer_for(Path("a.CSV")).name == "csv"


def test_csv_minimal_columns(tmp_path):
    p = tmp_path / "gps.csv"
    p.write_text("time,speed,x,z\n0,100,0,0\n1,100,27.8,0\n2,100,55.6,0\n", encoding="utf-8")
    (lap,) = CsvImporter().load(p)
    assert set(lap.channels) == {"time", "dist", "speed", "x", "z"}


def test_csv_g_force_columns_are_kept(tmp_path):
    p = tmp_path / "g.csv"
    p.write_text(
        "time,speed,x,z,g_lat,g_lon\n0,100,0,0,0.5,-1\n1,100,27.8,0,0.6,-1.1\n", encoding="utf-8"
    )
    (lap,) = CsvImporter().load(p)
    assert list(lap.channels["g_lat"]) == [0.5, 0.6] and list(lap.channels["g_lon"]) == [-1.0, -1.1]
