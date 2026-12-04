"""Command line: lapbench <command> (or python -m lapbench <command>).

Recording and analysis are separate processes that share nothing but the lap files in
storage.DATA_DIR: `lapbench record ac` writes a file per finished lap, `lapbench serve` reads
whatever files exist.
"""

from __future__ import annotations

import argparse
import dataclasses
import logging
import sys
import threading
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

    commands.add_parser("serve", help="serve the web app; it picks up new lap files as they appear")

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

    app = create_app(LapStore(storage.DATA_DIR))
    server = make_server(HOST, PORT, app, threaded=True)

    url = f"http://{HOST}:{PORT}/"
    print(
        f"lapbench is running at {url}  (laps from {storage.DATA_DIR}; Ctrl+C to stop)", flush=True
    )

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

    return 0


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


COMMANDS = {"record": cmd_record, "recorder": cmd_record, "serve": cmd_serve, "import": cmd_import}


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)

    if hasattr(args, "plugin_run"):
        return args.plugin_run(args)
    return COMMANDS[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
