import logging

import pytest

from lapbench.__main__ import main
from lapbench.sources import load_plugins, source_name


def test_plugins_auto_discovered():
    assert {"ac", "demo", "csv_import"} <= set(load_plugins())


def test_broken_plugin_does_not_stop_discovery(tmp_path, monkeypatch, caplog):
    pkg = tmp_path / "fakeplugs"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "good.py").write_text("LOADED = True\n", encoding="utf-8")
    (pkg / "bad.py").write_text("raise RuntimeError('half-written plugin')\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    with caplog.at_level(logging.ERROR):
        assert load_plugins("fakeplugs") == ["good"]
    assert "bad" in caplog.text


def test_source_names():
    load_plugins()
    assert source_name("ac") == "Assetto Corsa" and source_name("demo") == "Demo"
    assert source_name("csv") == "CSV import" and source_name("zzz") == "zzz"


def test_live_sources_declare_their_own_sample_rate():
    from lapbench.sources import live_source
    from lapbench.sources.ac.live import ACLiveSource

    assert ACLiveSource(reader=object()).sample_hz == 60.0
    load_plugins()
    assert live_source("ac").sample_hz == 60.0 and live_source("demo").sample_hz == 60.0


def test_recorder_uses_the_source_rate(tmp_path):
    from lapbench.__main__ import _make_recorder
    from lapbench.storage import LapStore

    class Source:
        sample_hz = 120.0

    assert _make_recorder(LapStore(tmp_path), Source()).sample_hz == 120.0
