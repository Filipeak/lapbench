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

from lapbench.server import create_app
from lapbench.sources import load_plugins
from lapbench.sources.csv_import import CsvImporter
from lapbench.sources.demo import generate_demo_laps
from lapbench.storage import LapStore

EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


class Node:
    def __init__(self, tag, attrs, parent=None):
        self.tag, self.attrs, self.parent, self.children, self.text = (
            tag,
            dict(attrs),
            parent,
            [],
            "",
        )

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

    def find_all(self, tag=None, id=None, cls=None):
        return [
            n
            for n in self.walk()
            if (tag is None or n.tag == tag)
            and (id is None or n.attrs.get("id") == id)
            and (cls is None or cls in (n.attrs.get("class") or "").split())
        ]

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


DEMO_CHARTS = 8


def checks_for(dom: Node, mode: str) -> list[tuple[str, bool]]:
    if mode == "empty":
        return [
            (
                "empty state visible",
                "No laps yet" in dom.all_text() and "hidden" not in dom.find(id="empty").attrs,
            ),
            ("main hidden", "hidden" in dom.find(id="main").attrs),
        ]
    laps = dom.find(id="laps")
    rows = laps.find(tag="tbody").find_all(tag="tr") if laps else []
    out = [
        ("lap rows + session header", len(rows) >= 2),
        ("session header row", any("sess" in (r.attrs.get("class") or "") for r in rows)),
        ("track selector populated", len(dom.find(id="track").find_all(tag="option")) >= 1),
        ("car selector populated", len(dom.find(id="car").find_all(tag="option")) >= 1),
        (
            "best lap ticked by default",
            sum("checked" in i.attrs for i in laps.find_all(tag="input")) >= 1,
        ),
        ("empty state hidden", "hidden" in dom.find(id="empty").attrs),
    ]
    return out + (demo_checks(dom) if mode == "demo" else csv_checks(dom))


def demo_checks(dom):
    svg = dom.find(id="map")
    ticked = sum("checked" in i.attrs for i in dom.find(id="laps").find_all(tag="input"))
    return [
        (f"{DEMO_CHARTS} uPlot charts", len(dom.find_all(cls="uplot")) == DEMO_CHARTS),
        ("readout panel rendered", bool(dom.find(id="ro").all_text().strip())),
        ("map has a track surface", len(svg.find_all(tag="polygon")) == 1),
        (
            "map has 2 edges + 1 line per ticked lap",
            len(svg.find_all(tag="polyline")) == 2 + ticked,
        ),
        ("map has a viewBox", bool(svg.attrs.get("viewbox"))),
        ("maximize button", dom.find(id="maxbtn") is not None),
        ("track label names the source", "Demo" in dom.find(id="track").all_text()),
        ("wheel slip chart present", "Wheel slip" in dom.find(id="plots").all_text()),
        (
            "G-G circle shown under the plots",
            "hidden" not in dom.find(id="gg").attrs
            and len(dom.find(id="gg").find_all(tag="canvas")) == 2,
        ),
        ("corner list has rows", len(dom.find(id="corner-list").find_all(cls="corner")) >= 3),
        ("corner dots on the map", len(svg.find_all(cls="corner-dot")) >= 3),
        ("theoretical best shown", "Theoretical best" in dom.find(id="corner-theo").all_text()),
        (
            "a show / hide chip per chart + G-G, plus All / None",
            len(dom.find(id="plot-toggles").find_all(tag="button")) == DEMO_CHARTS + 3,
        ),
        ("corner markers button on the map", dom.find(id="marksbtn") is not None),
        ("gain / loss line button on the map", dom.find(id="gainbtn") is not None),
        (
            "corner list sorts by time lost or typical gap",
            len(dom.find(id="corner-list").find_all(tag="th")) == 3,
        ),
    ]


def csv_checks(dom):
    """A lap with only the required channels (time, speed, x, z), like a GPS logger."""
    svg = dom.find(id="map")
    plots_text = dom.find(id="plots").all_text()
    return [
        ("only delta + speed charts", len(dom.find_all(cls="uplot")) == 2),
        (
            "no pedal / gear / rpm plots",
            not any(w in plots_text for w in ("Throttle", "Brake", "Gear", "RPM")),
        ),
        (
            "map draws the line without edges",
            len(svg.find_all(tag="polygon")) == 0 and len(svg.find_all(tag="polyline")) == 1,
        ),
        ("track label names the source", "CSV import" in dom.find(id="track").all_text()),
        ("no G-G circle without G data", "hidden" in dom.find(id="gg").attrs),
    ]


def write_minimal_csv(path: Path) -> Path:
    import math

    r, lines = 150.0, ["time,speed,x,z"]
    for i in range(int(2 * math.pi * r / 20 * 10)):
        t = i / 10
        a = 20 * t / r
        lines.append(f"{t},72,{r * math.cos(a):.2f},{r * math.sin(a):.2f}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--empty", action="store_true")
    ap.add_argument(
        "--csv-minimal", action="store_true", help="one imported lap with only required channels"
    )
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
        mode = "empty" if args.empty else "csv" if args.csv_minimal else "demo"
        if mode == "demo":
            generate_demo_laps(LapStore(root), laps=3, track=args.track, layout=args.layout)
        elif mode == "csv":
            load_plugins()
            for lap in CsvImporter().load(write_minimal_csv(root / "gps.csv"), track="gps_test"):
                LapStore(root).save(lap)
        server = make_server("127.0.0.1", 0, create_app(LapStore(root)), threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
        common = [
            edge,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--virtual-time-budget=10000",
            f"--window-size={args.size}",
            f"--user-data-dir={root / 'edge'}",
        ]
        dom_html = subprocess.run(
            common + ["--dump-dom", url],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=90,
        ).stdout
        if args.screenshot:
            subprocess.run(
                common + [f"--screenshot={args.screenshot.resolve()}", url],
                capture_output=True,
                timeout=90,
            )
        server.shutdown()
    builder = TreeBuilder()
    builder.feed(dom_html)
    results = checks_for(builder.root, mode)
    for name, ok in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    failed = [n for n, ok in results if not ok]
    print(f"{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
