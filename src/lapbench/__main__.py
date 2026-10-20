"""Command line: lapbench <command> (or python -m lapbench <command>)."""
from __future__ import annotations

import argparse
import logging
import sys
import threading
from pathlib import Path

from .config import Settings, load_settings
from .model import Lap
from .storage import LapStore


def fmt_lap_time(ms: int) -> str:
    minutes, rest = divmod(ms, 60_000)
    return f"{minutes}:{rest / 1000:06.3f}"


def describe_lap(lap: Lap) -> str:
    m = lap.meta
    flags = ["valid" if m.valid else "cut"] + (["out lap"] if m.out_lap else []) + (["in lap"] if m.in_lap else [])
    return f"saved lap {m.lap_number:<3} {fmt_lap_time(m.lap_time_ms)}  {', '.join(flags)}"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="lapbench", description="Record, import and analyse racing laps.")
    p.add_argument("--config", type=Path, default=Path("lapbench.toml"), help="settings file (optional)")
    p.add_argument("--data-dir", type=Path, help="where laps are stored (default: data)")
    sub = p.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="record laps in the background and serve the web app")
    run.add_argument("--source", help="live source (default: `source` in the settings file)")
    run.add_argument("--no-browser", action="store_true")
    run.add_argument("--host")
    run.add_argument("--port", type=int)

    rec = sub.add_parser("record", help="only record laps")
    rec.add_argument("--source", help="live source (default: `source` in the settings file)")

    serve = sub.add_parser("serve", help="only serve the web app")
    serve.add_argument("--host")
    serve.add_argument("--port", type=int)

    probe = sub.add_parser("probe", help="capture raw AC shared memory to a file")
    probe.add_argument("--out", type=Path, required=True)
    probe.add_argument("--seconds", type=float)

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
    return p


def _settings(args) -> Settings:
    return load_settings(args.config, data_dir=args.data_dir, host=getattr(args, "host", None),
                         port=getattr(args, "port", None))


def _make_recorder(store: LapStore, settings: Settings):
    from .recorder import LapRecorder

    def on_lap(lap: Lap) -> None:
        store.save(lap)
        print(describe_lap(lap), flush=True)

    return LapRecorder(on_lap, sample_hz=settings.sample_hz, new_session_id=store.new_session_id)


def _live_source(args, settings: Settings):
    """The live source named by --source or the settings file; None (after an error message) if unset."""
    from .sources import live_source, live_source_names, load_plugins

    load_plugins()
    name = args.source or settings.source
    if not name:
        print(f"no live source: pass --source or set source in {args.config} "
              f"(available: {', '.join(live_source_names())})", file=sys.stderr)
        return None, None
    try:
        return name, live_source(name, settings)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return None, None


def cmd_record(args) -> int:
    from .recorder import run_recorder

    settings = _settings(args)
    name, source = _live_source(args, settings)
    if source is None:
        return 2
    recorder = _make_recorder(LapStore(settings.data_dir), settings)
    stop = threading.Event()
    print(f"recording from {name} into {settings.data_dir} - drive! (Ctrl+C to stop)", flush=True)
    try:
        run_recorder(source, recorder, settings.sample_hz, stop)
    except KeyboardInterrupt:
        stop.set()
        recorder.flush()
    finally:
        source.close()
    return 0


def cmd_probe(args) -> int:
    from .probe import capture
    from .sources.ac.shm import SharedMemoryReader

    settings = _settings(args)
    stop = threading.Event()
    reader = SharedMemoryReader()
    print(f"capturing AC shared memory to {args.out} (Ctrl+C to stop)", flush=True)
    count = 0
    try:
        count = capture(reader, args.out, args.seconds, hz=settings.sample_hz, stop=stop)
    except KeyboardInterrupt:
        stop.set()
    finally:
        reader.close()
    print(f"done{f': {count} records' if count else ''}", flush=True)
    return 0


def cmd_demo(args) -> int:
    from .sources.demo import generate_demo_laps

    settings = _settings(args)
    laps = generate_demo_laps(LapStore(settings.data_dir), settings, laps=args.laps, track=args.track,
                              layout=args.layout, seed=args.seed)
    for lap in laps:
        print(describe_lap(lap), flush=True)
    print(f"{len(laps)} demo laps saved to {settings.data_dir}", flush=True)
    return 0


def _serve(settings: Settings, store: LapStore, open_browser: bool = False):
    from werkzeug.serving import make_server

    from .server import create_app

    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    server = make_server(settings.host, settings.port, create_app(store, settings), threaded=True)
    url = f"http://{settings.host}:{settings.port}/"
    print(f"lapbench is running at {url}  (Ctrl+C to stop)", flush=True)
    if open_browser:
        import webbrowser
        webbrowser.open(url)
    return server


def cmd_serve(args) -> int:
    settings = _settings(args)
    server = _serve(settings, LapStore(settings.data_dir))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def cmd_run(args) -> int:
    from .recorder import run_recorder

    settings = _settings(args)
    store = LapStore(settings.data_dir)
    name, source = _live_source(args, settings)
    if source is None:
        return 2
    recorder = _make_recorder(store, settings)
    stop = threading.Event()
    thread = threading.Thread(target=run_recorder, args=(source, recorder, settings.sample_hz, stop),
                              name="recorder", daemon=True)
    thread.start()
    print(f"recording from {name} into {settings.data_dir}", flush=True)
    server = _serve(settings, store, open_browser=not args.no_browser)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        thread.join(timeout=3)
        source.close()
        server.server_close()
    return 0


def cmd_import(args) -> int:
    from .sources import importer_for, load_plugins

    settings = _settings(args)
    load_plugins()
    store = LapStore(settings.data_dir)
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


COMMANDS = {"record": cmd_record, "probe": cmd_probe, "demo": cmd_demo, "serve": cmd_serve, "run": cmd_run,
            "import": cmd_import}


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    handler = COMMANDS.get(args.command)
    if handler is None:
        print(f"'{args.command}' is not implemented yet", file=sys.stderr)
        return 2
    return handler(args)


if __name__ == "__main__":
    sys.exit(main())
