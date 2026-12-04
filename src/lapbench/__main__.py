"""Command line: lapbench <command> (or python -m lapbench <command>).

Recording and analysis are separate processes that share nothing but the lap files in
storage.DATA_DIR: `lapbench record <source>` writes a file per finished lap, `lapbench serve` reads
whatever files exist. `lapbench start <source>` runs both from one window: the recorder in a
process of its own, the web app in this one.
"""

from __future__ import annotations

import argparse
import dataclasses
import logging
import socket
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

from . import storage
from .model import Lap, describe_lap
from .storage import LapStore

# Hardcoded on purpose (no config file).
HOST = "127.0.0.1"
PORT = 8765


def build_parser() -> argparse.ArgumentParser:
    from .sources import live_source_names, load_plugins, plugin_commands

    load_plugins()
    parser = argparse.ArgumentParser(
        prog="lapbench", description="Record, import and analyse racing laps."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    record_parser = commands.add_parser(
        "record", aliases=["recorder"], help="record laps from a live source into the data folder"
    )
    sources = ", ".join(live_source_names())
    record_parser.add_argument("source", help=f"live source plugin ({sources})")

    serve_parser = commands.add_parser(
        "serve", help="serve the web app; it picks up new lap files as they appear"
    )
    _add_browser_flag(serve_parser)

    start_parser = commands.add_parser(
        "start", help="record from a live source and serve the web app, from one window"
    )
    start_parser.add_argument("source", help=f"live source plugin ({sources})")
    _add_browser_flag(start_parser)

    import_parser = commands.add_parser("import", help="import laps from a file")
    import_parser.add_argument("file", type=Path)
    import_parser.add_argument(
        "--source", help="source id stored with the imported laps (default: the importer's)"
    )
    import_parser.add_argument("--track")
    import_parser.add_argument("--layout")
    import_parser.add_argument("--car")

    for command in plugin_commands():
        plugin_parser = commands.add_parser(command.name, help=command.help)
        command.configure(plugin_parser)
        plugin_parser.set_defaults(plugin_run=command.run)

    return parser


def _add_browser_flag(parser) -> None:
    parser.add_argument(
        "--no-browser",
        dest="browser",
        action="store_false",
        help="don't open the web app in the browser",
    )


def _already_running() -> bool:
    """True when something already answers on HOST:PORT, usually a lapbench started earlier.

    Binding the port can't tell: on Windows the server's SO_REUSEADDR lets a second server bind a
    port that is already in use.
    """
    try:
        with socket.create_connection((HOST, PORT), timeout=0.5):
            return True
    except OSError:
        return False


def _say_already_running() -> None:
    print(
        f"port {PORT} is already in use: lapbench is probably already running in another window.",
        file=sys.stderr,
    )


def _make_recorder(store: LapStore, source):
    """A recorder for `source`, sampling at the rate the source declares."""
    from .recorder import LapRecorder

    def on_lap(lap: Lap) -> None:
        store.save(lap)
        print(describe_lap(lap), flush=True)

    return LapRecorder(on_lap, sample_hz=source.sample_hz, new_session_id=store.new_session_id)


def cmd_record(args) -> int:
    from .recorder import run_recorder
    from .sources import live_source

    try:
        source = live_source(args.source)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2

    recorder = _make_recorder(LapStore(storage.DATA_DIR), source)
    stop = threading.Event()
    print(
        f"recording from {args.source} into {storage.DATA_DIR} - drive! (Ctrl+C to stop)",
        flush=True,
    )

    try:
        run_recorder(source, recorder, source.sample_hz, stop)
    except KeyboardInterrupt:
        stop.set()
        recorder.flush()
    finally:
        source.close()

    return 0


def cmd_serve(args) -> int:
    from werkzeug.serving import make_server

    from .server import create_app

    # Keep werkzeug from logging every request.
    logging.getLogger("werkzeug").setLevel(logging.WARNING)

    if _already_running():
        _say_already_running()
        return 1

    app = create_app(LapStore(storage.DATA_DIR))
    try:
        server = make_server(HOST, PORT, app, threaded=True)
    except OSError as exc:
        print(
            f"cannot start the web app on port {PORT}: {exc}\n"
            "lapbench is probably already running in another window.",
            file=sys.stderr,
        )
        return 1

    url = f"http://{HOST}:{PORT}/"
    print(
        f"lapbench is running at {url}  (laps from {storage.DATA_DIR}; Ctrl+C to stop)", flush=True
    )

    # The server is already listening, so the browser's first request just waits for it.
    if args.browser:
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

    return 0


def cmd_start(args) -> int:
    from .sources import live_source_names

    if args.source not in live_source_names():
        known = ", ".join(live_source_names()) or "none"
        print(f"unknown live source {args.source!r}; known: {known}", file=sys.stderr)
        return 2

    if _already_running():
        _say_already_running()
        return 1

    recorder = subprocess.Popen([sys.executable, "-m", "lapbench", "record", args.source])
    try:
        return cmd_serve(args)
    finally:
        # Ctrl+C reaches the recorder too: give it a moment to save, then make sure it stops.
        try:
            recorder.wait(timeout=5)
        except subprocess.TimeoutExpired:
            recorder.terminate()


def cmd_import(args) -> int:
    from .sources import importer_for

    store = LapStore(storage.DATA_DIR)
    try:
        importer = importer_for(args.file)
        laps = importer.load(
            args.file, source=args.source, track=args.track, layout=args.layout, car=args.car
        )
    except (OSError, ValueError) as exc:
        print(f"cannot import {args.file}: {exc}", file=sys.stderr)
        return 1

    # The store hands out the session ids, so an import never overwrites a lap.
    session_ids: dict[str, str] = {}
    for lap in laps:
        meta = lap.meta
        if meta.session_id not in session_ids:
            session_ids[meta.session_id] = store.new_session_id(meta.source, meta.session_started)

        stored_meta = dataclasses.replace(meta, session_id=session_ids[meta.session_id])
        stored_lap = Lap(stored_meta, lap.channels)
        store.save(stored_lap)
        print(describe_lap(stored_lap), flush=True)

    return 0


COMMANDS = {
    "record": cmd_record,
    "recorder": cmd_record,
    "serve": cmd_serve,
    "start": cmd_start,
    "import": cmd_import,
}


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)

    if hasattr(args, "plugin_run"):
        return args.plugin_run(args)
    return COMMANDS[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
