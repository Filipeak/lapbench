"""CLI shape: record and serve are separate processes that share only the lap files; no config."""

import importlib
from pathlib import Path

import pytest
from helpers import make_channels, make_meta

from lapbench.__main__ import build_parser, main
from lapbench.model import Lap
from lapbench.server import create_app
from lapbench.storage import DATA_DIR, LapStore


def test_record_takes_the_source_as_argument():
    a = build_parser().parse_args(["record", "ac"])
    assert (a.command, a.source) == ("record", "ac")
    assert build_parser().parse_args(["recorder", "ac"]).source == "ac"


def test_record_requires_a_source():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["record"])


@pytest.mark.parametrize(
    "argv", [["run"], ["--config", "x.toml", "serve"], ["--data-dir", "d", "serve"]]
)
def test_no_run_command_and_no_config_flags(argv):
    with pytest.raises(SystemExit):
        build_parser().parse_args(argv)


def test_record_unknown_source_fails_cleanly(capsys):
    assert main(["record", "nope"]) == 2
    err = capsys.readouterr().err
    assert "unknown live source 'nope'" in err and "ac" in err


def test_data_dir_is_the_project_data_folder():
    assert DATA_DIR == Path(__file__).resolve().parents[1] / "data"


def test_there_is_no_config_module():
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("lapbench.config")


def test_serve_picks_up_laps_written_by_a_separate_recorder(tmp_path):
    client = create_app(LapStore(tmp_path)).test_client()  # the running `lapbench serve`
    assert client.get("/api/tracks").json == []
    LapStore(tmp_path).save(
        Lap(make_meta(), make_channels(10))
    )  # `lapbench record` in another process
    assert [t["track"] for t in client.get("/api/tracks").json] == ["t"]
