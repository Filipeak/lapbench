"""Command line: lapbench <command> (or python -m lapbench <command>).

Recording and analysis are separate processes that share nothing but the lap files in DATA_DIR:
`lapbench record ac` writes a file per finished lap, `lapbench serve` reads whatever files exist.
"""
from __future__ import annotations

import argparse
import logging
import sys
import threading
from pathlib import Path

from .model import Lap
from .storage import LapStore

# Hardcoded on purpose (no config file). The project's own data folder, so `record` and `serve`
# always meet in the same place whichever terminal or folder they are started from.
DATA_DIR = Path(__file__).resolve().parents[2] / "data"
HOST, PORT = "127.0.0.1", 8765


def fmt_lap_time(ms: int) -> str:
    minutes, rest = divmod(ms, 60_000)
    return f"{minutes}:{rest / 1000:06.3f}"


def describe_lap(lap: Lap) -> str:
    m = lap.meta
    flags = ["valid" if m.valid else "cut"] + (["out lap"] if m.out_lap else []) + (["in lap"] if m.in_lap else [])
    return f"saved lap {m.lap_number:<3} {fmt_lap_time(m.lap_time_ms)}  {', '.join(flags)}"


def build_parser() -> argparse.ArgumentParser:
    from .sources import live_source_names, load_plugins, plugin_commands

    load_plugins()
    p = argparse.ArgumentParser(prog="lapbench", description="Record, import and analyse racing laps.")
    sub = p.add_subparsers(dest="command", required=True)

    rec = sub.add_parser("record", aliases=["recorder"], help="record laps from a live source into the data folder")
    rec.add_argument("source", help=f"live source plugin ({', '.join(live_source_names())})")

    sub.add_parser("serve", help="serve the web app; it picks up new lap files as they appear")

    demo = sub.add_parser("demo", help="generate synthetic demo laps")
    demo.add_argument("--laps", type=int, default=5)
    demo.add_argument("--track", default="demo_ring")
    demo.add_argument("--layout", default="")
    demo.add_argument("--seed", type=int, default=0)

    imp = sub.add_parser("import", help="import laps from a file")
    imp.add_argument("file", type=Path)
    imp.add_argument("--source", help="source id stored with the imported laps (default: the importer's)")
    imp.add_argument("--track")
    imp.add_argument("--layout")
    imp.add_argument("--car")

    for cmd in plugin_commands():
        cp = sub.add_parser(cmd.name, help=cmd.help)
        cmd.configure(cp)
        cp.set_defaults(plugin_run=cmd.run)
    return p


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
    recorder = _make_recorder(LapStore(DATA_DIR), source)
    stop = threading.Event()
    print(f"recording from {args.source} into {DATA_DIR} - drive! (Ctrl+C to stop)", flush=True)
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

    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    server = make_server(HOST, PORT, create_app(LapStore(DATA_DIR)), threaded=True)
    print(f"lapbench is running at http://{HOST}:{PORT}/  (laps from {DATA_DIR}; Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def cmd_demo(args) -> int:
    from .sources.demo import generate_demo_laps

    laps = generate_demo_laps(LapStore(DATA_DIR), laps=args.laps, track=args.track, layout=args.layout, seed=args.seed)
    for lap in laps:
        print(describe_lap(lap), flush=True)
    print(f"{len(laps)} demo laps saved to {DATA_DIR}", flush=True)
    return 0


def cmd_import(args) -> int:
    from .sources import importer_for

    store = LapStore(DATA_DIR)
    try:
        importer = importer_for(args.file)
        laps = importer.load(args.file, source=args.source, track=args.track, layout=args.layout, car=args.car)
    except (OSError, ValueError) as exc:
        print(f"cannot import {args.file}: {exc}", file=sys.stderr)
        return 1
    for lap in laps:
        store.save(lap)
        print(describe_lap(lap), flush=True)
    return 0


COMMANDS = {"record": cmd_record, "recorder": cmd_record, "serve": cmd_serve, "demo": cmd_demo, "import": cmd_import}


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    if hasattr(args, "plugin_run"):
        return args.plugin_run(args)
    return COMMANDS[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
