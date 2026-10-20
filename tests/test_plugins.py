import logging

import pytest

from lapbench.__main__ import main
from lapbench.config import load_settings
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


def test_settings_source(tmp_path):
    cfg = tmp_path / "lapbench.toml"
    cfg.write_text('source = "ac"\n', encoding="utf-8")
    assert load_settings(cfg).source == "ac" and load_settings(tmp_path / "none.toml").source is None


@pytest.mark.parametrize("command", ["record", "run"])
def test_live_commands_without_source_fail_cleanly(tmp_path, capsys, command):
    assert main(["--config", str(tmp_path / "none.toml"), "--data-dir", str(tmp_path), command]) == 2
    err = capsys.readouterr().err
    assert "no live source" in err and "ac" in err


def test_live_sources_declare_their_own_sample_rate():
    from lapbench.config import Settings
    from lapbench.sources import live_source
    from lapbench.sources.ac.live import ACLiveSource

    assert ACLiveSource(Settings(), reader=object()).sample_hz == 60.0
    assert ACLiveSource(Settings(plugins={"ac": {"sample_hz": 100}}), reader=object()).sample_hz == 100.0
    load_plugins()
    assert live_source("demo", Settings()).sample_hz == 60.0
    assert live_source("demo", Settings(plugins={"demo": {"sample_hz": 30}})).sample_hz == 30.0


def test_ac_probe_uses_the_ac_rate():
    from lapbench.config import Settings
    from lapbench.sources.ac.live import ac_sample_hz

    assert ac_sample_hz(Settings()) == 60.0 and ac_sample_hz(Settings(plugins={"ac": {"sample_hz": 120}})) == 120.0


def test_recorder_uses_the_source_rate(tmp_path):
    from lapbench.__main__ import _make_recorder
    from lapbench.storage import LapStore

    class Source:
        sample_hz = 120.0

    assert _make_recorder(LapStore(tmp_path), Source()).sample_hz == 120.0


def test_core_settings_have_no_sample_rate_and_warn_about_old_keys(tmp_path, caplog):
    cfg = tmp_path / "lapbench.toml"
    cfg.write_text("sample_hz = 100\n", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        s = load_settings(cfg)
    assert not hasattr(s, "sample_hz")
    assert "sample_hz" in caplog.text and "ignored" in caplog.text
