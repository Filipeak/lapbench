import logging

from lapbench.sources import live_source, load_plugins, source_name


def test_plugins_auto_discovered():
    assert {"ac", "demo", "csv_import"} <= set(load_plugins())


def test_broken_plugin_does_not_stop_discovery(tmp_path, monkeypatch, caplog):
    package = tmp_path / "fakeplugs"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "good.py").write_text("LOADED = True\n", encoding="utf-8")
    (package / "bad.py").write_text("raise RuntimeError('half-written plugin')\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))

    with caplog.at_level(logging.ERROR):
        loaded = load_plugins("fakeplugs")

    assert loaded == ["good"]
    assert "bad" in caplog.text


def test_source_names():
    load_plugins()

    assert source_name("ac") == "Assetto Corsa"
    assert source_name("demo") == "Demo"
    assert source_name("csv") == "CSV import"
    # Unknown sources fall back to their id.
    assert source_name("zzz") == "zzz"


def test_live_sources_declare_their_own_sample_rate():
    from lapbench.sources.ac.live import ACLiveSource

    assert ACLiveSource(reader=object()).sample_hz == 60.0

    load_plugins()
    assert live_source("ac").sample_hz == 60.0
    assert live_source("demo").sample_hz == 60.0


def test_recorder_uses_the_source_rate(tmp_path):
    from lapbench.__main__ import _make_recorder
    from lapbench.storage import LapStore

    class Source:
        sample_hz = 120.0

    recorder = _make_recorder(LapStore(tmp_path), Source())

    assert recorder.sample_hz == 120.0
