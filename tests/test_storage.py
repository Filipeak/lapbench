import json
from datetime import datetime

import numpy as np
import pytest
from helpers import make_channels, make_meta

from lapbench.model import REQUIRED_CHANNELS, Lap, make_session_id
from lapbench.storage import LapStore


def test_lap_id_format():
    meta = make_meta(session_id="ac-20261020-143200", lap_number=7)

    assert meta.id == "ac-20261020-143200-007"


def test_make_session_id():
    started = datetime(2026, 10, 20, 14, 32, 5)

    assert make_session_id("ac", started) == "ac-20261020-143205"


def test_lap_rejects_missing_or_unequal_channels():
    missing_x = make_channels(100)
    del missing_x["x"]
    with pytest.raises(ValueError):
        Lap(make_meta(), missing_x)

    short_speed = make_channels(100)
    short_speed["speed"] = short_speed["speed"][:-1]
    with pytest.raises(ValueError):
        Lap(make_meta(), short_speed)


def test_save_load_roundtrip(tmp_path):
    # "abs" is an extra channel on top of the standard ones.
    channels = {**make_channels(500), "abs": np.zeros(500)}
    lap = Lap(make_meta(track_name="Brands Hatch GP"), channels)
    store = LapStore(tmp_path)

    store.save(lap)
    loaded = store.load(lap.meta.id)

    assert loaded.meta == lap.meta
    assert np.allclose(loaded.channels["speed"], lap.channels["speed"])
    assert "abs" in loaded.channels
    assert loaded.channels["gear"].dtype.kind == "i"


def test_load_unknown_lap_raises_keyerror(tmp_path):
    with pytest.raises(KeyError):
        LapStore(tmp_path).load("ac-20990101-000000-001")


def _meta(session_started, lap_number, car="c1"):
    """Meta for lap `lap_number` of an `ac` session started at `session_started`."""
    return make_meta(
        session_id=make_session_id("ac", session_started),
        session_started=session_started,
        lap_number=lap_number,
        car=car,
    )


def test_list_filters_and_sorts(tmp_path):
    older = datetime(2026, 10, 19, 10, 0, 0)
    newer = datetime(2026, 10, 20, 9, 0, 0)
    metas = (
        _meta(older, 2),
        _meta(older, 3),
        _meta(newer, 3),
        _meta(newer, 2),
        _meta(newer, 4, car="c2"),
    )
    store = LapStore(tmp_path)
    for meta in metas:
        store.save(Lap(meta, make_channels(10)))

    c1_ids = [meta.id for meta in store.list(track="t", car="c1")]

    # Newest session first, then lap order within each session.
    assert c1_ids == [
        "ac-20261020-090000-002",
        "ac-20261020-090000-003",
        "ac-20261019-100000-002",
        "ac-20261019-100000-003",
    ]

    c2_cars = [meta.car for meta in store.list(car="c2")]
    assert c2_cars == ["c2"]


def test_list_ignores_corrupt_file(tmp_path):
    session_dir = tmp_path / "laps" / "x"
    session_dir.mkdir(parents=True)
    (session_dir / "lap_001.npz").write_bytes(b"junk")

    assert LapStore(tmp_path).list() == []


def test_save_leaves_no_temp_files(tmp_path):
    LapStore(tmp_path).save(Lap(make_meta(), make_channels(10)))

    assert not list(tmp_path.rglob("*.tmp*"))


def test_new_session_id_never_reuses_existing(tmp_path):
    store = LapStore(tmp_path)
    started = datetime(2026, 10, 20, 14, 32, 5)

    first = store.new_session_id("ac", started)
    second = store.new_session_id("ac", started)

    assert first == "ac-20261020-143205"
    # The second id is moved on to the next free second.
    assert second == "ac-20261020-143206"


def test_lap_with_only_required_channels_roundtrips(tmp_path):
    channels = {name: np.linspace(0, 1, 50) for name in REQUIRED_CHANNELS}
    lap = Lap(make_meta(), channels)

    LapStore(tmp_path).save(lap)
    loaded = LapStore(tmp_path).load(lap.meta.id)

    assert set(loaded.channels) == set(REQUIRED_CHANNELS)


def test_optional_channels_may_be_missing():
    channels = make_channels(20)
    for name in ("rpm", "throttle", "brake", "steer", "gear", "y"):
        del channels[name]

    # Passes as long as building the lap does not raise.
    Lap(make_meta(), channels)


def test_format1_file_still_loads(tmp_path):
    # Format 1 called the source "game".
    meta = make_meta().to_dict()
    meta["game"] = meta.pop("source")
    meta["format"] = 1

    path = tmp_path / "laps" / meta["session_id"] / "lap_002.npz"
    path.parent.mkdir(parents=True)
    meta_json = np.array(json.dumps(meta))
    np.savez_compressed(path, meta_json=meta_json, **make_channels(10))

    store = LapStore(tmp_path)
    (listed,) = store.list()

    assert listed.source == "ac"
    assert store.load(listed.id).meta.source == "ac"
    assert store.list(source="ac")
    assert not store.list(source="demo")
