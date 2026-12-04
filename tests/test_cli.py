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
    args = build_parser().parse_args(["record", "ac"])
    assert args.command == "record"
    assert args.source == "ac"

    # "recorder" is an alias of "record"
    alias_args = build_parser().parse_args(["recorder", "ac"])
    assert alias_args.source == "ac"


def test_record_requires_a_source():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["record"])


@pytest.mark.parametrize(
    "argv",
    [
        ["run"],
        ["--config", "x.toml", "serve"],
        ["--data-dir", "d", "serve"],
    ],
)
def test_no_run_command_and_no_config_flags(argv):
    with pytest.raises(SystemExit):
        build_parser().parse_args(argv)


def test_record_unknown_source_fails_cleanly(capsys):
    exit_code = main(["record", "nope"])
    err = capsys.readouterr().err

    assert exit_code == 2
    assert "unknown live source 'nope'" in err
    # the message lists the sources that do exist
    assert "ac" in err


def test_data_dir_is_the_project_data_folder():
    project_root = Path(__file__).resolve().parents[1]
    assert DATA_DIR == project_root / "data"


def test_there_is_no_config_module():
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("lapbench.config")


def test_serve_picks_up_laps_written_by_a_separate_recorder(tmp_path):
    # the running `lapbench serve`
    client = create_app(LapStore(tmp_path)).test_client()
    assert client.get("/api/tracks").json == []

    # `lapbench record` in another process, with its own store on the same folder
    recorder_store = LapStore(tmp_path)
    recorder_store.save(Lap(make_meta(), make_channels(10)))

    tracks = client.get("/api/tracks").json
    assert [track["track"] for track in tracks] == ["t"]
