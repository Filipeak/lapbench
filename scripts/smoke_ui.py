"""Smoke-check the real web app in headless Microsoft Edge.

Starts the server on a free port against a temporary data dir (3 demo laps, or none with --empty),
dumps the rendered DOM with headless Edge and checks it. Exit code 0 = pass (or Edge not found).

    .venv/Scripts/python scripts/smoke_ui.py [--empty]
        [--track ks_brands_hatch --layout gp] [--screenshot out.png]
"""

from __future__ import annotations

import argparse
import logging
import math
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

# uPlot charts the demo laps produce.
DEMO_CHARTS = 8


class Node:
    def __init__(self, tag, attrs, parent=None):
        self.tag = tag
        self.attrs = dict(attrs)
        self.parent = parent
        self.children = []
        self.text = ""

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()

    def matches(self, tag=None, id=None, cls=None):
        if tag is not None and self.tag != tag:
            return False
        if id is not None and self.attrs.get("id") != id:
            return False
        if cls is not None:
            classes = (self.attrs.get("class") or "").split()
            if cls not in classes:
                return False
        return True

    def find_all(self, tag=None, id=None, cls=None):
        return [node for node in self.walk() if node.matches(tag, id, cls)]

    def find(self, **kw):
        found = self.find_all(**kw)
        return found[0] if found else None

    def all_text(self):
        return self.text + "".join(child.all_text() for child in self.children)


class TreeBuilder(HTMLParser):
    VOID = {"meta", "link", "input", "br", "img", "hr", "source", "col"}

    def __init__(self):
        super().__init__()
        self.root = Node("root", [])
        self.current = self.root

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.current)
        self.current.children.append(node)
        if tag not in self.VOID:
            self.current = node

    def handle_startendtag(self, tag, attrs):
        self.current.children.append(Node(tag, attrs, self.current))

    def handle_endtag(self, tag):
        # Close up to the matching open tag; an end tag with no open match is ignored.
        node = self.current
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self.current = node.parent

    def handle_data(self, data):
        self.current.text += data


def find_edge() -> str | None:
    for path in EDGE_PATHS:
        if Path(path).exists():
            return path
    return shutil.which("msedge")


def ticked_laps(dom: Node) -> int:
    inputs = dom.find(id="laps").find_all(tag="input")
    return sum("checked" in box.attrs for box in inputs)


def checks_for(dom: Node, mode: str) -> list[tuple[str, bool]]:
    if mode == "empty":
        empty_state = dom.find(id="empty")
        empty_visible = "No laps yet" in dom.all_text() and "hidden" not in empty_state.attrs
        return [
            ("empty state visible", empty_visible),
            ("main hidden", "hidden" in dom.find(id="main").attrs),
        ]

    laps = dom.find(id="laps")
    rows = laps.find(tag="tbody").find_all(tag="tr") if laps else []
    has_session_row = any("sess" in (row.attrs.get("class") or "") for row in rows)
    track_options = dom.find(id="track").find_all(tag="option")
    car_options = dom.find(id="car").find_all(tag="option")

    common = [
        ("lap rows + session header", len(rows) >= 2),
        ("session header row", has_session_row),
        ("track selector populated", len(track_options) >= 1),
        ("car selector populated", len(car_options) >= 1),
        ("best lap ticked by default", ticked_laps(dom) >= 1),
        ("empty state hidden", "hidden" in dom.find(id="empty").attrs),
    ]
    if mode == "demo":
        return common + demo_checks(dom)
    return common + csv_checks(dom)


def demo_checks(dom):
    svg = dom.find(id="map")
    charts = dom.find_all(cls="uplot")
    gg = dom.find(id="gg")
    gg_shown = "hidden" not in gg.attrs and len(gg.find_all(tag="canvas")) == 2
    corner_list = dom.find(id="corner-list")
    plot_toggles = dom.find(id="plot-toggles").find_all(tag="button")

    # Two track edges plus one line per ticked lap.
    expected_polylines = 2 + ticked_laps(dom)

    # The cursor dots (one per ticked lap, shown or hidden) sit above the corner dots and land
    # right on them while hovering, so they must let clicks through.
    cursor_dots = [dot for dot in svg.find_all(tag="circle") if "visibility" in dot.attrs]
    clicks_reach_corners = bool(cursor_dots) and all(
        dot.parent.attrs.get("pointer-events") == "none" for dot in cursor_dots
    )

    return [
        (f"{DEMO_CHARTS} uPlot charts", len(charts) == DEMO_CHARTS),
        ("readout panel rendered", bool(dom.find(id="ro").all_text().strip())),
        ("map has a track surface", len(svg.find_all(tag="polygon")) == 1),
        (
            "map has 2 edges + 1 line per ticked lap",
            len(svg.find_all(tag="polyline")) == expected_polylines,
        ),
        ("map has a viewBox", bool(svg.attrs.get("viewbox"))),
        ("maximize button", dom.find(id="maxbtn") is not None),
        ("track label names the source", "Demo" in dom.find(id="track").all_text()),
        ("wheel slip chart present", "Wheel slip" in dom.find(id="plots").all_text()),
        ("G-G circle shown under the plots", gg_shown),
        ("corner list has rows", len(corner_list.find_all(cls="corner")) >= 3),
        ("corner dots on the map", len(svg.find_all(cls="corner-dot")) >= 3),
        ("cursor dots let clicks through to the corner dots", clicks_reach_corners),
        ("theoretical best shown", "Theoretical best" in dom.find(id="corner-theo").all_text()),
        (
            "a show / hide chip per chart + G-G, plus All / None",
            len(plot_toggles) == DEMO_CHARTS + 3,
        ),
        ("corner markers button on the map", dom.find(id="marksbtn") is not None),
        ("gain / loss line button on the map", dom.find(id="gainbtn") is not None),
        (
            "corner list sorts by time lost or typical gap",
            len(corner_list.find_all(tag="th")) == 3,
        ),
    ]


def csv_checks(dom):
    """A lap with only the required channels (time, speed, x, z), like a GPS logger."""
    svg = dom.find(id="map")
    charts = dom.find_all(cls="uplot")
    plots_text = dom.find(id="plots").all_text()

    has_pedal_plots = any(word in plots_text for word in ("Throttle", "Brake", "Gear", "RPM"))
    line_without_edges = (
        len(svg.find_all(tag="polygon")) == 0 and len(svg.find_all(tag="polyline")) == 1
    )

    return [
        ("only delta + speed charts", len(charts) == 2),
        ("no pedal / gear / rpm plots", not has_pedal_plots),
        ("map draws the line without edges", line_without_edges),
        ("track label names the source", "CSV import" in dom.find(id="track").all_text()),
        ("no G-G circle without G data", "hidden" in dom.find(id="gg").attrs),
    ]


def write_minimal_csv(path: Path) -> Path:
    """One lap of a 150 m radius circle at 72 km/h, with only the required columns."""
    radius = 150.0
    speed = 20  # m/s, the 72 km/h written to the file
    sample_hz = 10
    lap_seconds = 2 * math.pi * radius / speed

    lines = ["time,speed,x,z"]
    for i in range(int(lap_seconds * sample_hz)):
        t = i / sample_hz
        angle = speed * t / radius
        x = radius * math.cos(angle)
        z = radius * math.sin(angle)
        lines.append(f"{t},72,{x:.2f},{z:.2f}")

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--empty", action="store_true")
    parser.add_argument(
        "--csv-minimal", action="store_true", help="one imported lap with only required channels"
    )
    parser.add_argument("--track", default="demo_ring")
    parser.add_argument("--layout", default="")
    parser.add_argument("--screenshot", type=Path)
    parser.add_argument("--size", default="1400,1700")
    return parser.parse_args()


def add_laps(root: Path, mode: str, args) -> None:
    if mode == "demo":
        generate_demo_laps(LapStore(root), laps=3, track=args.track, layout=args.layout)
    elif mode == "csv":
        load_plugins()
        csv_path = write_minimal_csv(root / "gps.csv")
        for lap in CsvImporter().load(csv_path, track="gps_test"):
            LapStore(root).save(lap)


def render(edge: str, root: Path, args) -> str:
    """Serve the app from `root` and return the DOM Edge renders; also screenshot it if asked."""
    server = make_server("127.0.0.1", 0, create_app(LapStore(root)), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"

    edge_command = [
        edge,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--virtual-time-budget=10000",
        f"--window-size={args.size}",
        f"--user-data-dir={root / 'edge'}",
    ]
    dump = subprocess.run(
        edge_command + ["--dump-dom", url],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=90,
    )
    if args.screenshot:
        subprocess.run(
            edge_command + [f"--screenshot={args.screenshot.resolve()}", url],
            capture_output=True,
            timeout=90,
        )

    server.shutdown()
    return dump.stdout


def main() -> int:
    args = parse_args()
    logging.getLogger("werkzeug").setLevel(logging.ERROR)

    edge = find_edge()
    if not edge:
        print("skipped: Microsoft Edge not found")
        return 0

    if args.empty:
        mode = "empty"
    elif args.csv_minimal:
        mode = "csv"
    else:
        mode = "demo"

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        add_laps(root, mode, args)
        dom_html = render(edge, root, args)

    builder = TreeBuilder()
    builder.feed(dom_html)
    results = checks_for(builder.root, mode)

    for name, ok in results:
        status = "PASS" if ok else "FAIL"
        print(f"{status}  {name}")

    failed = [name for name, ok in results if not ok]
    passed = len(results) - len(failed)
    print(f"{passed}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
