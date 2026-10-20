from datetime import datetime

import numpy as np
import pytest

from helpers import make_channels, make_meta
from lapbench.config import load_settings
from lapbench.model import REQUIRED_CHANNELS, Lap, make_session_id
from lapbench.storage import LapStore


def test_lap_id_format():
    assert make_meta(session_id="ac-20261020-143200", lap_number=7).id == "ac-20261020-143200-007"


def test_make_session_id():
    assert make_session_id("ac", datetime(2026, 10, 20, 14, 32, 5)) == "ac-20261020-143205"


def test_lap_rejects_missing_or_unequal_channels():
    ch = make_channels(100)
    del ch["x"]
    with pytest.raises(ValueError):
        Lap(make_meta(), ch)
    ch = make_channels(100)
    ch["speed"] = ch["speed"][:-1]
    with pytest.raises(ValueError):
        Lap(make_meta(), ch)


def test_save_load_roundtrip(tmp_path):
    lap = Lap(make_meta(track_name="Brands Hatch GP"), {**make_channels(500), "abs": np.zeros(500)})
    store = LapStore(tmp_path)
    store.save(lap)
    back = store.load(lap.meta.id)
    assert back.meta == lap.meta
    assert np.allclose(back.channels["speed"], lap.channels["speed"])
    assert "abs" in back.channels
    assert back.channels["gear"].dtype.kind == "i"


def test_load_unknown_lap_raises_keyerror(tmp_path):
    with pytest.raises(KeyError):
        LapStore(tmp_path).load("ac-20990101-000000-001")


def _meta(session_started, lap_number, car="c1"):
    return make_meta(
        session_id=make_session_id("ac", session_started), session_started=session_started,
        lap_number=lap_number, car=car,
    )


def test_list_filters_and_sorts(tmp_path):
    older, newer = datetime(2026, 10, 19, 10, 0, 0), datetime(2026, 10, 20, 9, 0, 0)
    store = LapStore(tmp_path)
    for meta in (_meta(older, 2), _meta(older, 3), _meta(newer, 3), _meta(newer, 2), _meta(newer, 4, car="c2")):
        store.save(Lap(meta, make_channels(10)))
    ids = [m.id for m in store.list(track="t", car="c1")]
    assert ids == [
        "ac-20261020-090000-002", "ac-20261020-090000-003",
        "ac-20261019-100000-002", "ac-20261019-100000-003",
    ]
    assert [m.car for m in store.list(car="c2")] == ["c2"]


def test_list_ignores_corrupt_file(tmp_path):
    bad = tmp_path / "laps" / "x"
    bad.mkdir(parents=True)
    (bad / "lap_001.npz").write_bytes(b"junk")
    assert LapStore(tmp_path).list() == []


def test_save_leaves_no_temp_files(tmp_path):
    LapStore(tmp_path).save(Lap(make_meta(), make_channels(10)))
    assert not list(tmp_path.rglob("*.tmp*"))


def test_load_settings_defaults_and_overrides(tmp_path):
    s = load_settings(tmp_path / "missing.toml", port=9000, host=None)
    assert s.port == 9000 and s.host == "127.0.0.1" and s.sample_hz == 60.0


def test_load_settings_reads_toml(tmp_path):
    cfg = tmp_path / "lapbench.toml"
    cfg.write_text('data_dir = "laps_here"\nac_root = "D:/AC"\nsample_hz = 50\n', encoding="utf-8")
    s = load_settings(cfg)
    assert s.data_dir.name == "laps_here" and str(s.ac_root).replace("\\", "/") == "D:/AC" and s.sample_hz == 50


def test_new_session_id_never_reuses_existing(tmp_path):
    store = LapStore(tmp_path)
    t = datetime(2026, 10, 20, 14, 32, 5)
    a, b = store.new_session_id("ac", t), store.new_session_id("ac", t)
    assert a == "ac-20261020-143205" and b == "ac-20261020-143206"


def test_lap_with_only_required_channels_roundtrips(tmp_path):
    ch = {k: np.linspace(0, 1, 50) for k in REQUIRED_CHANNELS}
    lap = Lap(make_meta(), ch)
    LapStore(tmp_path).save(lap)
    assert set(LapStore(tmp_path).load(lap.meta.id).channels) == set(REQUIRED_CHANNELS)


def test_optional_channels_may_be_missing():
    ch = make_channels(20)
    for k in ("rpm", "throttle", "brake", "steer", "gear", "y"):
        del ch[k]
    Lap(make_meta(), ch)


def test_format1_file_still_loads(tmp_path):
    import json

    meta = make_meta().to_dict()
    meta["game"] = meta.pop("source")
    meta["format"] = 1
    path = tmp_path / "laps" / meta["session_id"] / "lap_002.npz"
    path.parent.mkdir(parents=True)
    np.savez_compressed(path, meta_json=np.array(json.dumps(meta)), **make_channels(10))
    store = LapStore(tmp_path)
    (m,) = store.list()
    assert m.source == "ac" and store.load(m.id).meta.source == "ac"
    assert store.list(source="ac") and not store.list(source="demo")
