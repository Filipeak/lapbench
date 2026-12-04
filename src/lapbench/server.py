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
    return Response(
        json.dumps(obj, allow_nan=False, separators=(",", ":")),
        status=status,
        mimetype="application/json",
    )


def _series(values, decimals: int | None) -> list:
    arr = np.asarray(values)
    if arr.dtype.kind in "iu":
        return arr.tolist()
    arr = arr.astype(float)
    if decimals is not None:
        arr = np.round(arr, decimals)
    return [v if math.isfinite(v) else None for v in arr.tolist()]


def _xz(points: np.ndarray | None, step: int) -> dict | None:
    if points is None:
        return None
    return {"x": _series(points[::step, 0], 2), "z": _series(points[::step, 1], 2)}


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
    groups: dict[tuple, dict] = {}
    for m in metas:
        g = groups.setdefault(
            (m.source, m.track, m.layout),
            {
                "source": m.source,
                "source_name": source_name(m.source),
                "track": m.track,
                "layout": m.layout,
                "track_name": None,
                "cars": {},
                "laps": 0,
                "last_recorded": m.session_started.isoformat(),
            },
        )
        g["track_name"] = g["track_name"] or m.track_name
        g["laps"] += 1
        g["last_recorded"] = max(g["last_recorded"], m.session_started.isoformat())
        car = g["cars"].setdefault(m.car, {"car": m.car, "car_name": m.car_name, "laps": 0})
        car["car_name"] = car["car_name"] or m.car_name
        car["laps"] += 1
    out = []
    for g in groups.values():
        g["cars"] = sorted(g["cars"].values(), key=lambda c: -c["laps"])
        out.append(g)
    return sorted(out, key=lambda g: g["last_recorded"], reverse=True)


def create_app(store: LapStore) -> Flask:
    load_plugins()
    app = Flask(__name__, static_folder=str(WEB_DIR), static_url_path="")
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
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
        a = request.args
        metas = store.list(
            source=a.get("source"), track=a.get("track"), layout=a.get("layout"), car=a.get("car")
        )
        tags = tag_laps(metas)
        sessions, seen = [], set()
        for m in metas:
            if m.session_id not in seen:
                seen.add(m.session_id)
                sessions.append({"id": m.session_id, "started": m.session_started.isoformat()})
        return _json({"sessions": sessions, "laps": [_lap_summary(m, tags[m.id]) for m in metas]})

    @app.get("/api/laps/<lap_id>/data")
    def lap_data(lap_id: str):
        try:
            lap = store.load(lap_id)
            ref_id = request.args.get("ref")
            ref = store.load(ref_id) if ref_id and ref_id != lap_id else None
        except KeyError:
            abort(404)
        ch = lap.channels
        delta = None
        if ref is not None:
            delta = _series(
                compute_delta(ch["dist"], ch["time"], ref.channels["dist"], ref.channels["time"]),
                DECIMALS["delta"],
            )
        return _json(
            {
                "id": lap_id,
                "channels": {k: _series(v, DECIMALS.get(k)) for k, v in ch.items()},
                "delta": delta,
            }
        )

    corner_cache: dict[tuple, tuple[tuple, dict]] = {}  # track+car -> (its splits, {lap id: rows})

    @app.get("/api/corners")
    def corners():
        """Splits of the lap (the track's named corners, else found in the fastest clean lap), every lap's
        metrics per split, the best clean run of each split and their total (the theoretical best)."""
        a = request.args
        source, track, layout = a.get("source", ""), a.get("track", ""), a.get("layout", "")
        metas = store.list(source=source, track=track, layout=layout, car=a.get("car"))
        if not metas:
            abort(404)
        clean = [m for m in metas if m.valid and not m.out_lap and not m.in_lap]
        marker_meta = min(clean or metas, key=lambda m: m.lap_time_ms)
        try:
            marker = store.load(marker_meta.id).channels
        except KeyError:
            abort(404)
        length = marker_meta.track_length or float(np.max(marker["dist"]))
        prov = provider_for(source)
        geom = prov.get(track, layout) if prov else None
        kind, splits = "sections", splits_from_sections(geom.sections, length) if geom else []
        if not splits:
            kind, splits = "detected", detect_splits(marker["dist"], marker["speed"], length)
        cache_key = (source, track, layout, a.get("car"))
        cached_splits, rows_cache = corner_cache.get(cache_key, (None, {}))
        if cached_splits != tuple(splits):
            rows_cache = {}
            corner_cache[cache_key] = (tuple(splits), rows_cache)
        rows = {}
        for m in metas:
            if m.id not in rows_cache:
                try:
                    rows_cache[m.id] = corner_metrics(
                        marker if m.id == marker_meta.id else store.load(m.id).channels, splits
                    )
                except KeyError:  # deleted since it was listed
                    continue
            rows[m.id] = rows_cache[m.id]
        best, theoretical = best_per_split(rows, {m.id for m in clean})
        out = []
        for s, r in zip(splits, rows.get(marker_meta.id, [])):
            at = (s.start + s.end) / 2 if s.straight or r is None else r["min_at"]
            out.append(
                {
                    "name": s.name,
                    "start": round(s.start, 1),
                    "end": round(s.end, 1),
                    "straight": s.straight,
                    "x": value_at(marker, "x", at),
                    "z": value_at(marker, "z", at),
                }
            )
        return _json(
            {
                "kind": kind if splits else "none",
                "length": round(length, 1),
                "corners": out,
                "laps": rows,
                "best": best,
                "theoretical_best": theoretical,
                "best_lap": min(clean, key=lambda m: m.lap_time_ms).id if clean else None,
            }
        )

    @app.get("/api/geometry")
    def geometry():
        a = request.args
        prov = provider_for(a.get("source", ""))
        geom = prov.get(a.get("track", ""), a.get("layout", "")) if prov else None
        if geom is None:
            abort(404)
        step = max(1, math.ceil(len(geom.center) / MAX_GEOMETRY_POINTS))
        return _json(
            {
                "length": geom.length,
                "name": geom.name,
                "center": _xz(geom.center, step),
                "left": _xz(geom.left, step),
                "right": _xz(geom.right, step),
            }
        )

    return app
