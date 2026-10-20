"""Smoke-check the real web app in headless Microsoft Edge.

Starts the server on a free port against a temporary data dir (3 demo laps, or none with --empty),
dumps the rendered DOM with headless Edge and checks it. Exit code 0 = pass (or Edge not found).

    .venv/Scripts/python scripts/smoke_ui.py [--empty] [--track ks_brands_hatch --layout gp] [--screenshot out.png]
"""
from __future__ import annotations

import argparse
import logging
import shutil
import subprocess
import sys
import tempfile
import threading
from html.parser import HTMLParser
from pathlib import Path

from werkzeug.serving import make_server

from telemetry.config import Settings
from telemetry.server import create_app
from telemetry.sources.demo import generate_demo_laps
from telemetry.storage import LapStore

EDGE_PATHS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]


class Node:
    def __init__(self, tag, attrs, parent=None):
        self.tag, self.attrs, self.parent, self.children, self.text = tag, dict(attrs), parent, [], ""

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

    def find_all(self, tag=None, id=None, cls=None):
        return [n for n in self.walk() if (tag is None or n.tag == tag) and (id is None or n.attrs.get("id") == id)
                and (cls is None or cls in (n.attrs.get("class") or "").split())]

    def find(self, **kw):
        found = self.find_all(**kw)
        return found[0] if found else None

    def all_text(self):
        return self.text + "".join(c.all_text() for c in self.children)


class TreeBuilder(HTMLParser):
    VOID = {"meta", "link", "input", "br", "img", "hr", "source", "col"}

    def __init__(self):
        super().__init__()
        self.root = self.cur = Node("root", [])

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.cur)
        self.cur.children.append(node)
        if tag not in self.VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, attrs, self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.text += data


def find_edge() -> str | None:
    return next((p for p in EDGE_PATHS if Path(p).exists()), None) or shutil.which("msedge")


def checks_for(dom: Node, empty: bool) -> list[tuple[str, bool]]:
    if empty:
        return [("empty state visible", "No laps yet" in dom.all_text() and "hidden" not in dom.find(id="empty").attrs),
                ("main hidden", "hidden" in dom.find(id="main").attrs)]
    laps = dom.find(id="laps")
    rows = laps.find(tag="tbody").find_all(tag="tr") if laps else []
    out = [
        ("lap rows + session header >= 4", len(rows) >= 4),
        ("session header row", any("sess" in (r.attrs.get("class") or "") for r in rows)),
        ("track selector populated", len(dom.find(id="track").find_all(tag="option")) >= 1),
        ("car selector populated", len(dom.find(id="car").find_all(tag="option")) >= 1),
        ("best lap ticked by default", sum("checked" in i.attrs for i in laps.find_all(tag="input")) >= 1),
        ("empty state hidden", "hidden" in dom.find(id="empty").attrs),
    ]
    for extra in EXTRA_CHECKS:
        out.extend(extra(dom))
    return out


EXTRA_CHECKS: list = []   # later tasks append (dom) -> [(name, ok)] callables


def plot_checks(dom):
    return [("7 uPlot charts", len(dom.find_all(cls="uplot")) == 7),
            ("readout panel rendered", bool(dom.find(id="ro").all_text().strip()))]


EXTRA_CHECKS.append(plot_checks)


def map_checks(dom):
    svg = dom.find(id="map")
    ticked = sum("checked" in i.attrs for i in dom.find(id="laps").find_all(tag="input"))
    return [("map has a track surface", len(svg.find_all(tag="polygon")) == 1),
            ("map has 2 edges + 1 line per ticked lap", len(svg.find_all(tag="polyline")) == 2 + ticked),
            ("map has a viewBox", bool(svg.attrs.get("viewbox"))),
            ("maximize button", dom.find(id="maxbtn") is not None)]


EXTRA_CHECKS.append(map_checks)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--empty", action="store_true")
    ap.add_argument("--track", default="demo_ring")
    ap.add_argument("--layout", default="")
    ap.add_argument("--screenshot", type=Path)
    ap.add_argument("--size", default="1400,1700")
    args = ap.parse_args()

    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    edge = find_edge()
    if not edge:
        print("skipped: Microsoft Edge not found")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        settings = Settings(data_dir=root)
        if not args.empty:
            generate_demo_laps(LapStore(root), settings, laps=3, track=args.track, layout=args.layout)
        server = make_server("127.0.0.1", 0, create_app(LapStore(root), settings), threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
        common = [edge, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--virtual-time-budget=10000",
                  f"--window-size={args.size}", f"--user-data-dir={root / 'edge'}"]
        dom_html = subprocess.run(common + ["--dump-dom", url], capture_output=True, text=True,
                                  encoding="utf-8", timeout=90).stdout
        if args.screenshot:
            subprocess.run(common + [f"--screenshot={args.screenshot.resolve()}", url], capture_output=True, timeout=90)
        server.shutdown()
    builder = TreeBuilder()
    builder.feed(dom_html)
    results = checks_for(builder.root, args.empty)
    for name, ok in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    failed = [n for n, ok in results if not ok]
    print(f"{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
