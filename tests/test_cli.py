"""CLI shape: record and serve are separate processes that share only the lap files; no config."""

import importlib
import socket
import subprocess
import sys
import webbrowser
from pathlib import Path

import pytest
import werkzeug.serving
from helpers import make_channels, make_meta

from lapbench import __main__ as cli
from lapbench import storage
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


class FakeServer:
    """Stands in for werkzeug's server: serve_forever() returns at once."""

    def serve_forever(self):
        pass

    def server_close(self):
        pass


def free_port() -> int:
    """A port nothing listens on, so a lapbench you have open doesn't affect the tests."""
    with socket.create_server(("127.0.0.1", 0)) as probe:
        return probe.getsockname()[1]


@pytest.fixture
def opened_urls(monkeypatch, tmp_path):
    """Run `serve` against a fake server and an empty data folder; collect the URLs it opens."""
    urls = []
    monkeypatch.setattr(cli, "PORT", free_port())
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path)
    monkeypatch.setattr(werkzeug.serving, "make_server", lambda *args, **kwargs: FakeServer())
    monkeypatch.setattr(webbrowser, "open", urls.append)
    return urls


def test_serve_opens_the_app_in_the_browser(opened_urls):
    assert main(["serve"]) == 0
    assert opened_urls == [f"http://127.0.0.1:{cli.PORT}/"]


def test_serve_no_browser_leaves_the_browser_alone(opened_urls):
    assert main(["serve", "--no-browser"]) == 0
    assert opened_urls == []


def test_serve_explains_a_busy_port(opened_urls, monkeypatch, capsys):
    def port_taken(*args, **kwargs):
        raise OSError("address already in use")

    monkeypatch.setattr(werkzeug.serving, "make_server", port_taken)

    assert main(["serve"]) == 1
    assert "already running" in capsys.readouterr().err
    assert opened_urls == []


class FakeRecorder:
    """Stands in for the `lapbench record` process that `start` launches."""

    launched = []

    def __init__(self, argv):
        FakeRecorder.launched.append(argv)
        self.terminated = False
        self.exits_by_itself = True

    def wait(self, timeout=None):
        if not self.exits_by_itself:
            raise subprocess.TimeoutExpired("lapbench record", timeout)
        return 0

    def terminate(self):
        self.terminated = True


@pytest.fixture
def fake_recorder(monkeypatch):
    FakeRecorder.launched = []
    monkeypatch.setattr(subprocess, "Popen", FakeRecorder)
    return FakeRecorder


def test_start_records_in_its_own_process_and_serves(opened_urls, fake_recorder):
    assert main(["start", "demo"]) == 0

    assert fake_recorder.launched == [[sys.executable, "-m", "lapbench", "record", "demo"]]
    assert opened_urls == [f"http://127.0.0.1:{cli.PORT}/"]


def test_start_stops_a_recorder_that_keeps_running(opened_urls, monkeypatch):
    recorders = []

    def launch(argv):
        recorder = FakeRecorder(argv)
        recorder.exits_by_itself = False
        recorders.append(recorder)
        return recorder

    monkeypatch.setattr(subprocess, "Popen", launch)

    assert main(["start", "demo", "--no-browser"]) == 0
    assert recorders[0].terminated


def test_start_unknown_source_fails_before_launching(fake_recorder, capsys):
    assert main(["start", "nope"]) == 2

    assert fake_recorder.launched == []
    assert "unknown live source 'nope'" in capsys.readouterr().err


@pytest.fixture
def lapbench_already_running(monkeypatch):
    """Something already listening on lapbench's port, like a lapbench started earlier."""
    listener = socket.create_server(("127.0.0.1", 0))
    monkeypatch.setattr(cli, "PORT", listener.getsockname()[1])
    yield
    listener.close()


def test_serve_refuses_to_start_a_second_lapbench(
    opened_urls, lapbench_already_running, monkeypatch, capsys
):
    # On Windows a second server could bind the busy port, so binding alone can't be the check.
    servers_made = []

    def make_server(*args, **kwargs):
        servers_made.append(args)
        return FakeServer()

    monkeypatch.setattr(werkzeug.serving, "make_server", make_server)

    assert main(["serve"]) == 1

    assert servers_made == []
    assert opened_urls == []
    assert "already running" in capsys.readouterr().err


def test_start_with_lapbench_already_running_launches_nothing(
    opened_urls, lapbench_already_running, fake_recorder, capsys
):
    assert main(["start", "demo"]) == 1

    assert fake_recorder.launched == []
    assert opened_urls == []
    assert "already running" in capsys.readouterr().err
