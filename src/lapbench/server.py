"""Flask app: JSON API over the lap store, plus the static frontend."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from flask import Flask, Response, abort, request

from .analysis import compute_delta, tag_laps
from .corners import best_per_split, corner_metrics, detect_splits, splits_from_sections, value_at
from .model import LapMeta
from .sources import geometry_provider, load_plugins, source_name
from .storage import LapStore

WEB_DIR = Path(__file__).parent / "web"
MAX_GEOMETRY_POINTS = 1500

# Decimal places each channel is rounded to in API responses; other channels are not rounded.
DECIMALS = {
    "time": 3,
    "dist": 2,
    "speed": 2,
    "throttle": 3,
    "brake": 3,
    "steer": 4,
    "rpm": 0,
    "x": 2,
    "y": 2,
    "z": 2,
    "delta": 3,
    "g_lat": 3,
    "g_lon": 3,
}


def _json(obj, status: int = 200) -> Response:
    body = json.dumps(obj, allow_nan=False, separators=(",", ":"))
    return Response(body, status=status, mimetype="application/json")


def _series(values, decimals: int | None) -> list:
    """A channel as a JSON-ready list: rounded to `decimals`, with non-finite values as None."""
    arr = np.asarray(values)
    if arr.dtype.kind in "iu":
        return arr.tolist()

    arr = arr.astype(float)
    if decimals is not None:
        arr = np.round(arr, decimals)

    return [v if math.isfinite(v) else None for v in arr.tolist()]


def _xz(points: np.ndarray | None, step: int) -> dict | None:
    """Every `step`-th point of an (n, 2) x-z array as {"x": [...], "z": [...]}."""
    if points is None:
        return None

    sampled = points[::step]
    return {"x": _series(sampled[:, 0], 2), "z": _series(sampled[:, 1], 2)}


def _lap_summary(meta: LapMeta, tags: list[str]) -> dict:
    return {
        "id": meta.id,
        "session_id": meta.session_id,
        "session_started": meta.session_started.isoformat(),
        "lap_number": meta.lap_number,
        "lap_time_ms": meta.lap_time_ms,
        "valid": meta.valid,
        "out_lap": meta.out_lap,
        "in_lap": meta.in_lap,
        "tags": tags,
        "track_length": meta.track_length,
    }


def _tracks(metas: list[LapMeta]) -> list[dict]:
    """Every track layout with laps, with its cars, most recently driven first."""
    groups: dict[tuple, dict] = {}
    for meta in metas:
        started = meta.session_started.isoformat()

        key = (meta.source, meta.track, meta.layout)
        if key not in groups:
            groups[key] = {
                "source": meta.source,
                "source_name": source_name(meta.source),
                "track": meta.track,
                "layout": meta.layout,
                "track_name": None,
                "cars": {},
                "laps": 0,
                "last_recorded": started,
            }
        group = groups[key]
        group["track_name"] = group["track_name"] or meta.track_name
        group["laps"] += 1
        group["last_recorded"] = max(group["last_recorded"], started)

        cars = group["cars"]
        if meta.car not in cars:
            cars[meta.car] = {"car": meta.car, "car_name": meta.car_name, "laps": 0}
        car = cars[meta.car]
        car["car_name"] = car["car_name"] or meta.car_name
        car["laps"] += 1

    # The car with the most laps first.
    for group in groups.values():
        group["cars"] = sorted(group["cars"].values(), key=lambda c: -c["laps"])

    return sorted(groups.values(), key=lambda g: g["last_recorded"], reverse=True)


def create_app(store: LapStore) -> Flask:
    load_plugins()
    app = Flask(__name__, static_folder=str(WEB_DIR), static_url_path="")
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0

    # Geometry providers by source id, created on first use.
    providers: dict[str, object] = {}

    def provider_for(source: str):
        if source not in providers:
            providers[source] = geometry_provider(source)
        return providers[source]

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.get("/api/tracks")
    def tracks():
        return _json(_tracks(store.list()))

    @app.get("/api/laps")
    def laps():
        args = request.args
        metas = store.list(
            source=args.get("source"),
            track=args.get("track"),
            layout=args.get("layout"),
            car=args.get("car"),
        )
        tags = tag_laps(metas)

        # Every session once, in the order of its first listed lap.
        sessions = []
        seen = set()
        for meta in metas:
            if meta.session_id in seen:
                continue
            seen.add(meta.session_id)
            sessions.append({"id": meta.session_id, "started": meta.session_started.isoformat()})

        summaries = [_lap_summary(meta, tags[meta.id]) for meta in metas]
        return _json({"sessions": sessions, "laps": summaries})

    @app.get("/api/laps/<lap_id>/data")
    def lap_data(lap_id: str):
        try:
            lap = store.load(lap_id)
            ref_id = request.args.get("ref")
            ref = None
            if ref_id and ref_id != lap_id:
                ref = store.load(ref_id)
        except KeyError:
            abort(404)

        ch = lap.channels
        delta = None
        if ref is not None:
            ref_ch = ref.channels
            delta_s = compute_delta(ch["dist"], ch["time"], ref_ch["dist"], ref_ch["time"])
            delta = _series(delta_s, DECIMALS["delta"])

        channels = {name: _series(values, DECIMALS.get(name)) for name, values in ch.items()}
        return _json({"id": lap_id, "channels": channels, "delta": delta})

    # Per track and car: (the splits the rows were computed for, {lap id: rows}).
    corner_cache: dict[tuple, tuple[tuple, dict]] = {}

    @app.get("/api/corners")
    def corners():
        """Splits of the lap, every lap's metrics per split, and the best of each split.

        The splits are the track's named corners, or else are found in the fastest clean lap. The
        best clean runs of all splits add up to the theoretical best.
        """
        args = request.args
        source = args.get("source", "")
        track = args.get("track", "")
        layout = args.get("layout", "")
        car = args.get("car")

        metas = store.list(source=source, track=track, layout=layout, car=car)
        if not metas:
            abort(404)

        # The fastest clean lap (else the fastest lap) places the corners on the map, and finds
        # them when the track has no named sections.
        clean = [m for m in metas if m.valid and not m.out_lap and not m.in_lap]
        marker_meta = min(clean or metas, key=lambda m: m.lap_time_ms)
        try:
            marker = store.load(marker_meta.id).channels
        except KeyError:
            abort(404)
        length = marker_meta.track_length or float(np.max(marker["dist"]))

        provider = provider_for(source)
        track_geometry = provider.get(track, layout) if provider else None

        kind = "sections"
        splits = splits_from_sections(track_geometry.sections, length) if track_geometry else []
        if not splits:
            kind = "detected"
            splits = detect_splits(marker["dist"], marker["speed"], length)

        # Metrics are cached per lap until the splits change.
        cache_key = (source, track, layout, car)
        cached_splits, rows_cache = corner_cache.get(cache_key, (None, {}))
        if cached_splits != tuple(splits):
            rows_cache = {}
            corner_cache[cache_key] = (tuple(splits), rows_cache)

        rows = {}
        for meta in metas:
            if meta.id not in rows_cache:
                try:
                    if meta.id == marker_meta.id:
                        channels = marker
                    else:
                        channels = store.load(meta.id).channels
                    rows_cache[meta.id] = corner_metrics(channels, splits)
                except KeyError:
                    # Deleted since it was listed.
                    continue

            rows[meta.id] = rows_cache[meta.id]

        clean_ids = {m.id for m in clean}
        best, theoretical = best_per_split(rows, clean_ids)

        # Each corner is marked on the map at its slowest point, a straight at its middle.
        markers = []
        for split, row in zip(splits, rows.get(marker_meta.id, [])):
            if split.straight or row is None:
                at = (split.start + split.end) / 2
            else:
                at = row["min_at"]

            markers.append(
                {
                    "name": split.name,
                    "start": round(split.start, 1),
                    "end": round(split.end, 1),
                    "straight": split.straight,
                    "x": value_at(marker, "x", at),
                    "z": value_at(marker, "z", at),
                }
            )

        best_lap = min(clean, key=lambda m: m.lap_time_ms).id if clean else None
        return _json(
            {
                "kind": kind if splits else "none",
                "length": round(length, 1),
                "corners": markers,
                "laps": rows,
                "best": best,
                "theoretical_best": theoretical,
                "best_lap": best_lap,
            }
        )

    @app.get("/api/geometry")
    def geometry():
        args = request.args
        provider = provider_for(args.get("source", ""))
        track_geometry = None
        if provider:
            track_geometry = provider.get(args.get("track", ""), args.get("layout", ""))
        if track_geometry is None:
            abort(404)

        # Send at most MAX_GEOMETRY_POINTS points per line, however long the track.
        step = max(1, math.ceil(len(track_geometry.center) / MAX_GEOMETRY_POINTS))
        return _json(
            {
                "length": track_geometry.length,
                "name": track_geometry.name,
                "center": _xz(track_geometry.center, step),
                "left": _xz(track_geometry.left, step),
                "right": _xz(track_geometry.right, step),
            }
        )

    return app
