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
